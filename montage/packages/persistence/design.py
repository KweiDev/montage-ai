"""SQLite adapter for regions, base garments, tasks, and placement instances."""
import hashlib
import io
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid4, uuid5

from PIL import Image

from montage.packages.domain.templates import TEMPLATE_ASSET_DIR, TEMPLATE_PAIRS
from montage.packages.domain.design import mirror_rect


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class DesignRepository:
    def __init__(self, database, files):
        self.db = database
        self.files = files

    def seed_templates(self):
        for key, category, hooded, label in TEMPLATE_PAIRS:
            base_id = str(uuid5(NAMESPACE_URL, f"montage-template-v2:{key}"))
            with closing(self.db.connect()) as conn:
                if conn.execute("SELECT 1 FROM base_asset WHERE base_asset_id=?", (base_id,)).fetchone():
                    continue
            with Image.open(TEMPLATE_ASSET_DIR / f"{key}.png") as pair:
                pair.load()
                midpoint = pair.width // 2
                views = (pair.crop((0, 0, midpoint, pair.height)),
                         pair.crop((midpoint, 0, pair.width, pair.height)))
                encoded = []
                for view in views:
                    output = io.BytesIO()
                    view.save(output, format="PNG")
                    encoded.append((output.getvalue(), view.width, view.height))
            saved = []
            try:
                for content, width, height in encoded:
                    saved.append((self.files.write(content, ".png"), content, width, height))
                now = utc_now()
                ids = [str(uuid5(NAMESPACE_URL, f"montage-template-v2:{key}:{side}"))
                       for side in ("front", "back")]
                with closing(self.db.connect()) as conn, conn:
                    for asset_id, (relative, content, width, height) in zip(ids, saved):
                        conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,
                            byte_size,width,height,created_at) VALUES(?,'template',?,?,'image/png',?,?,?,?)""",
                            (asset_id, relative, hashlib.sha256(content).hexdigest(), len(content),
                             width, height, now))
                    conn.execute("""INSERT INTO base_asset(base_asset_id,kind,category,hooded,label,
                        template_asset_id,back_template_asset_id,created_at)
                        VALUES(?,'template',?,?,?,?,?,?)""",
                        (base_id, category, None if hooded is None else int(hooded), label,
                         ids[0], ids[1], now))
            except Exception:
                for relative, *_ in saved:
                    self.files.remove(relative)
                raise
        # Keep legacy rows and files for tasks that selected them before upgrade.
        # They disappear from the selection shelf but remain resolvable by ID.
        with closing(self.db.connect()) as conn, conn:
            conn.execute("""UPDATE base_asset SET deleted_at=COALESCE(deleted_at,?)
                WHERE kind='template' AND back_template_asset_id IS NULL""", (utc_now(),))

    def image_exists(self, image_id):
        with closing(self.db.connect()) as conn:
            return bool(conn.execute("SELECT 1 FROM source_image WHERE image_id=? AND deleted_at IS NULL", (image_id,)).fetchone())

    def mark_image_reviewed(self,image_id):
        now=utc_now()
        with closing(self.db.connect()) as conn, conn:
            row=conn.execute("SELECT product_id FROM source_image WHERE image_id=? AND deleted_at IS NULL",
                (image_id,)).fetchone()
            if not row:return False
            conn.execute("UPDATE source_image SET reviewed_at=COALESCE(reviewed_at,?) WHERE image_id=?",
                (now,image_id))
            if row['product_id']:
                remaining=conn.execute("""SELECT 1 FROM source_image WHERE product_id=?
                    AND deleted_at IS NULL AND reviewed_at IS NULL""",(row['product_id'],)).fetchone()
                if not remaining:
                    conn.execute("""UPDATE source_image SET archived_at=COALESCE(archived_at,?)
                        WHERE product_id=? AND deleted_at IS NULL""",(now,row['product_id']))
            else:
                conn.execute("UPDATE source_image SET archived_at=COALESCE(archived_at,?) WHERE image_id=?",
                    (now,image_id))
            return True

    def archive_inbox_group(self,image_id):
        with closing(self.db.connect()) as conn, conn:
            row=conn.execute("SELECT product_id FROM source_image WHERE image_id=? AND deleted_at IS NULL",
                (image_id,)).fetchone()
            if not row:return False
            if row['product_id']:
                conn.execute("""UPDATE source_image SET archived_at=COALESCE(archived_at,?)
                    WHERE product_id=? AND deleted_at IS NULL""",(utc_now(),row['product_id']))
            else:
                conn.execute("UPDATE source_image SET archived_at=COALESCE(archived_at,?) WHERE image_id=?",
                    (utc_now(),image_id))
            return True

    def archive_all_pending(self):
        with closing(self.db.connect()) as conn, conn:
            rows=conn.execute("""SELECT image_id,product_id FROM source_image
                WHERE deleted_at IS NULL AND archived_at IS NULL""").fetchall()
            if rows:
                conn.execute("""UPDATE source_image SET archived_at=?
                    WHERE deleted_at IS NULL AND archived_at IS NULL""",(utc_now(),))
            return {"images":len(rows),"cards":len({r["product_id"] or r["image_id"] for r in rows})}

    def delete_all_archived(self):
        removed_files=set()
        with closing(self.db.connect()) as conn, conn:
            rows=conn.execute("""SELECT image_id,product_id,archived_at FROM source_image
                WHERE deleted_at IS NULL""").fetchall()
            groups={}
            for row in rows:
                groups.setdefault(row["product_id"] or row["image_id"],[]).append(row)
            deleted_cards=deleted_images=skipped_cards=skipped_images=0
            now=utc_now()
            for images in groups.values():
                if any(not image["archived_at"] for image in images):continue
                image_ids=[image["image_id"] for image in images]
                placeholders=",".join("?" for _ in image_ids)
                materials=conn.execute(f"""SELECT DISTINCT i.image_id,a.relative_path
                    FROM source_image i JOIN region_asset r ON r.image_id=i.image_id AND r.deleted_at IS NULL
                    LEFT JOIN file_asset a ON a.asset_id=i.material_asset_id
                    WHERE i.image_id IN ({placeholders})""",image_ids).fetchall()
                if any(not item["relative_path"] or not self.files.resolve(item["relative_path"]).is_file()
                       for item in materials):
                    skipped_cards+=1;skipped_images+=len(images)
                    continue
                assets=conn.execute(f"""SELECT DISTINCT a.relative_path FROM source_image i
                    JOIN file_asset a ON a.asset_id=i.original_asset_id OR a.asset_id=i.display_asset_id
                    WHERE i.image_id IN ({placeholders})""",image_ids).fetchall()
                removed_files.update(row["relative_path"] for row in assets)
                conn.execute(f"UPDATE source_image SET deleted_at=? WHERE image_id IN ({placeholders})",
                             [now,*image_ids])
                deleted_cards+=1;deleted_images+=len(images)
            result={"deleted_cards":deleted_cards,"deleted_images":deleted_images,
                    "skipped_cards":skipped_cards,"skipped_images":skipped_images}
        failed_files=0
        with closing(self.db.connect()) as conn:
            for relative_path in removed_files:
                still_used=conn.execute("""SELECT 1 FROM file_asset a JOIN source_image i
                    ON a.asset_id=i.original_asset_id OR a.asset_id=i.display_asset_id
                    WHERE a.relative_path=? AND i.deleted_at IS NULL""",(relative_path,)).fetchone()
                if still_used:continue
                try:self.files.remove(relative_path)
                except OSError:failed_files+=1
        result["files_failed_to_remove"]=failed_files
        return result

    def delete_marked_library_assets(self):
        material_images=set()
        with closing(self.db.connect()) as conn, conn:
            rows=conn.execute("""SELECT r.region_id,r.category,r.image_id,r.is_permanent FROM region_asset r
                WHERE r.deleted_at IS NULL""").fetchall()
            removable=[]
            skipped_permanent=skipped_in_use=0
            for row in rows:
                if row["is_permanent"]:
                    skipped_permanent+=1
                    continue
                used=conn.execute("""SELECT 1 FROM placement p JOIN design_task t
                    ON t.task_id=p.task_id WHERE p.region_id=? AND t.archived_at IS NULL
                    UNION SELECT 1 FROM design_task t JOIN base_asset b
                    ON b.base_asset_id=t.base_asset_id OR b.base_asset_id=t.back_base_asset_id
                    WHERE b.region_id=? AND t.archived_at IS NULL""",
                    (row["region_id"],row["region_id"])).fetchone()
                if used:skipped_in_use+=1
                else:removable.append(row)
            now=utc_now()
            for row in removable:
                conn.execute("UPDATE region_asset SET deleted_at=?,revision=revision+1 WHERE region_id=?",
                             (now,row["region_id"]))
                conn.execute("UPDATE base_asset SET deleted_at=? WHERE region_id=? AND kind='garment'",
                             (now,row["region_id"]))
                material_images.add(row["image_id"])
            result={"deleted":len(removable),"garments":sum(r["category"]=="garment" for r in removable),
                    "skipped_in_use":skipped_in_use,"skipped_permanent":skipped_permanent}
        self._remove_material_files(material_images)
        return result

    def _remove_material_files(self,image_ids):
        for image_id in set(image_ids):
            relative=None
            with closing(self.db.connect()) as conn,conn:
                active=conn.execute("SELECT 1 FROM region_asset WHERE image_id=? AND deleted_at IS NULL",
                                    (image_id,)).fetchone()
                if active:continue
                row=conn.execute("""SELECT a.relative_path FROM source_image i JOIN file_asset a
                    ON a.asset_id=i.material_asset_id WHERE i.image_id=?""",(image_id,)).fetchone()
                if row:
                    relative=row["relative_path"]
                    conn.execute("UPDATE source_image SET material_asset_id=NULL WHERE image_id=?",(image_id,))
            if relative:
                try:self.files.remove(relative)
                except OSError:pass

    def get_image(self,image_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT image_id,origin,image_role,image_index,display_width AS width,
                display_height AS height FROM source_image WHERE image_id=? AND deleted_at IS NULL""",(image_id,)).fetchone()
            return dict(row) if row else None

    def list_regions(self, image_id):
        with closing(self.db.connect()) as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM region_asset WHERE image_id=? AND deleted_at IS NULL ORDER BY created_at DESC,region_id DESC",(image_id,))]

    def get_region(self, region_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("SELECT * FROM region_asset WHERE region_id=? AND deleted_at IS NULL",(region_id,)).fetchone()
            return dict(row) if row else None

    def material_image_file(self,image_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT a.relative_path,a.mime_type,a.sha256,a.width,a.height
                FROM source_image i JOIN file_asset a ON a.asset_id=i.material_asset_id
                WHERE i.image_id=?""",(image_id,)).fetchone()
            return dict(row) if row else None

    def legacy_material_images(self):
        with closing(self.db.connect()) as conn:
            return [row["image_id"] for row in conn.execute("""SELECT i.image_id
                FROM source_image i WHERE i.deleted_at IS NOT NULL AND i.material_asset_id IS NULL
                AND EXISTS(SELECT 1 FROM region_asset r WHERE r.image_id=i.image_id
                  AND r.deleted_at IS NULL)""")]

    def legacy_display_file(self,image_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT a.relative_path FROM source_image i JOIN file_asset a
                ON a.asset_id=i.display_asset_id WHERE i.image_id=?""",(image_id,)).fetchone()
            return row["relative_path"] if row else None

    def save_material_image(self,image_id,content):
        with Image.open(io.BytesIO(content)) as image:width,height=image.size
        relative=self.files.write(content,".png")
        asset_id=str(uuid4());saved=False
        try:
            with closing(self.db.connect()) as conn,conn:
                conn.execute("BEGIN IMMEDIATE")
                row=conn.execute("""SELECT i.material_asset_id,a.relative_path AS old_path
                    FROM source_image i LEFT JOIN file_asset a ON a.asset_id=i.material_asset_id
                    WHERE i.image_id=? AND EXISTS(SELECT 1 FROM region_asset r
                      WHERE r.image_id=i.image_id AND r.deleted_at IS NULL)""",(image_id,)).fetchone()
                if row:
                    if row["old_path"] and self.files.resolve(row["old_path"]).is_file():
                        return True
                    conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,
                        byte_size,width,height,created_at) VALUES(?,'preview',?,?,'image/png',?,?,?,?)""",
                        (asset_id,relative,hashlib.sha256(content).hexdigest(),len(content),width,height,utc_now()))
                    conn.execute("UPDATE source_image SET material_asset_id=? WHERE image_id=?",
                                 (asset_id,image_id))
            saved=bool(row)
            return saved
        finally:
            if not saved:self.files.remove(relative)

    def insert_region(self, data, is_garment):
        with closing(self.db.connect()) as conn:
            with conn:
                conn.execute("""INSERT INTO region_asset(region_id,image_id,x,y,w,h,category,label,is_permanent,created_at,updated_at)
                    VALUES(:region_id,:image_id,:x,:y,:w,:h,:category,:label,:is_permanent,:created_at,:updated_at)""",
                    data|{"is_permanent":int(bool(data.get("is_permanent",False)))})
                if is_garment:
                    conn.execute("""INSERT INTO base_asset(base_asset_id,kind,category,hooded,label,region_id,created_at)
                        VALUES(?,'garment','other',NULL,?,?,?)""",(data["region_id"],data["label"] or "整件成衣",data["region_id"],data["created_at"]))

    def update_region(self, region_id, revision, data):
        with closing(self.db.connect()) as conn:
            with conn:
                row=conn.execute("SELECT category FROM region_asset WHERE region_id=? AND deleted_at IS NULL AND revision=?",(region_id,revision)).fetchone()
                if not row: return False
                if row["category"] != data["category"]:
                    used=conn.execute("SELECT 1 FROM base_asset WHERE region_id=? UNION SELECT 1 FROM placement WHERE region_id=?",(region_id,region_id)).fetchone()
                    if used: raise ValueError("referenced_region_category_immutable")
                changed=conn.execute("""UPDATE region_asset SET x=?,y=?,w=?,h=?,category=?,label=?,is_permanent=?,revision=revision+1,updated_at=?
                    WHERE region_id=? AND revision=?""",(data["x"],data["y"],data["w"],data["h"],data["category"],data["label"],int(bool(data["is_permanent"])),utc_now(),region_id,revision)).rowcount
                if not changed:return False
                if row["category"] == "garment" and data["category"] != "garment":
                    conn.execute("DELETE FROM base_asset WHERE region_id=?",(region_id,))
                elif row["category"] != "garment" and data["category"] == "garment":
                    conn.execute("""INSERT INTO base_asset(base_asset_id,kind,category,hooded,label,region_id,created_at)
                        VALUES(?,'garment','other',NULL,?,?,?)""",(region_id,data["label"] or "整件成衣",region_id,utc_now()))
                elif data["category"] == "garment":
                    conn.execute("UPDATE base_asset SET label=?,revision=revision+1 WHERE region_id=?",(data["label"] or "整件成衣",region_id))
                return True

    def delete_region(self, region_id, revision):
        image_id=None
        with closing(self.db.connect()) as conn:
            with conn:
                row=conn.execute("SELECT category,image_id FROM region_asset WHERE region_id=? AND deleted_at IS NULL AND revision=?",(region_id,revision)).fetchone()
                if not row: return False
                used=conn.execute("""SELECT 1 FROM placement p JOIN design_task t
                    ON t.task_id=p.task_id WHERE p.region_id=? AND t.archived_at IS NULL
                    UNION SELECT 1 FROM design_task t JOIN base_asset b
                    ON b.base_asset_id=t.base_asset_id OR b.base_asset_id=t.back_base_asset_id
                    WHERE b.region_id=? AND t.archived_at IS NULL""",(region_id,region_id)).fetchone()
                if used: raise ValueError("region_in_use")
                now=utc_now()
                conn.execute("UPDATE region_asset SET deleted_at=?,revision=revision+1 WHERE region_id=?",(now,region_id))
                conn.execute("UPDATE base_asset SET deleted_at=? WHERE region_id=?",(now,region_id))
                image_id=row["image_id"]
        if image_id:self._remove_material_files([image_id])
        return True

    def delete_image(self,image_id):
        with closing(self.db.connect()) as conn:
            with conn:
                row=conn.execute("SELECT 1 FROM source_image WHERE image_id=? AND deleted_at IS NULL",(image_id,)).fetchone()
                if not row:return False
                material=conn.execute("""SELECT EXISTS(SELECT 1 FROM region_asset r
                    WHERE r.image_id=i.image_id AND r.deleted_at IS NULL) AS has_region,
                    a.relative_path FROM source_image i LEFT JOIN file_asset a
                    ON a.asset_id=i.material_asset_id WHERE i.image_id=?""",(image_id,)).fetchone()
                if material["has_region"] and (not material["relative_path"]
                    or not self.files.resolve(material["relative_path"]).is_file()):
                    raise ValueError("MATERIAL_PREVIEW_MISSING")
                conn.execute("UPDATE source_image SET deleted_at=? WHERE image_id=?",(utc_now(),image_id))
                return True

    def list_bases(self):
        with closing(self.db.connect()) as conn:
            return [dict(r) for r in conn.execute("""SELECT b.*, COALESCE(r.image_id,'') AS image_id,
                COALESCE(r.is_permanent,0) AS is_permanent
                FROM base_asset b LEFT JOIN region_asset r ON r.region_id=b.region_id
                 LEFT JOIN source_image i ON i.image_id=r.image_id
                 WHERE b.deleted_at IS NULL AND (b.kind='template' OR (r.deleted_at IS NULL
                   AND (i.material_asset_id IS NOT NULL OR i.deleted_at IS NULL)))
                 ORDER BY CASE b.kind WHEN 'garment' THEN 0 ELSE 1 END,
                b.created_at DESC,b.base_asset_id DESC""")]

    def get_base(self,base_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT * FROM base_asset WHERE base_asset_id=?
                AND (deleted_at IS NULL OR (kind='template' AND EXISTS(
                    SELECT 1 FROM design_task WHERE archived_at IS NULL AND
                    (base_asset_id=base_asset.base_asset_id OR back_base_asset_id=base_asset.base_asset_id))))""",
                (base_id,)).fetchone()
            return dict(row) if row else None

    def base_asset_file(self,base_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT a.relative_path,a.mime_type,a.sha256 FROM base_asset b JOIN file_asset a
                ON a.asset_id=b.template_asset_id WHERE b.base_asset_id=? AND b.kind='template'""",(base_id,)).fetchone()
            return dict(row) if row else None

    def back_template_asset_file(self,base_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT a.relative_path,a.mime_type,a.sha256 FROM base_asset b JOIN file_asset a
                ON a.asset_id=b.back_template_asset_id WHERE b.base_asset_id=? AND b.kind='template'""",
                (base_id,)).fetchone()
            return dict(row) if row else None

    def prepared_asset_file(self,task_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT a.relative_path,a.sha256 FROM design_task t JOIN file_asset a
                ON a.asset_id=t.prepared_asset_id WHERE t.task_id=? AND t.archived_at IS NULL""",
                (task_id,)).fetchone()
            return dict(row) if row else None

    def list_details(self):
        with closing(self.db.connect()) as conn:
            return [dict(r) for r in conn.execute("""SELECT r.* FROM region_asset r JOIN source_image i ON i.image_id=r.image_id
                 WHERE r.deleted_at IS NULL AND (i.material_asset_id IS NOT NULL OR i.deleted_at IS NULL)
                   AND r.category<>'garment'
                ORDER BY r.created_at DESC,r.region_id DESC""")]

    def insert_task(self,data):
        with closing(self.db.connect()) as conn:
            with conn:
                conn.execute("""INSERT INTO design_task(task_id,name,category,gender,age_band,launch_season,view_mode,
                    base_asset_id,back_base_asset_id,garment_instruction,created_at,updated_at)
                    VALUES(:task_id,:name,:category,:gender,:age_band,:launch_season,:view_mode,
                    :base_asset_id,:back_base_asset_id,:garment_instruction,:created_at,:updated_at)""",data)

    def list_tasks(self):
        with closing(self.db.connect()) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM design_task WHERE archived_at IS NULL ORDER BY updated_at DESC,task_id DESC")]

    def get_task(self,task_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("SELECT * FROM design_task WHERE task_id=? AND archived_at IS NULL",(task_id,)).fetchone()
            return dict(row) if row else None

    def update_task(self,task_id,revision,data):
        with closing(self.db.connect()) as conn:
            with conn:
                current=conn.execute("SELECT view_mode FROM design_task WHERE task_id=? AND revision=? AND archived_at IS NULL",(task_id,revision)).fetchone()
                if not current:return False
                if data["view_mode"]=="front" and current["view_mode"]=="front_back":
                    if conn.execute("SELECT 1 FROM placement WHERE task_id=? AND target_view='back'",(task_id,)).fetchone():
                        raise ValueError("back_placements_exist")
                count=conn.execute("""UPDATE design_task SET name=:name,category=:category,gender=:gender,
                    age_band=:age_band,launch_season=:launch_season,view_mode=:view_mode,base_asset_id=:base_asset_id,
                    back_base_asset_id=:back_base_asset_id,
                    prepared_asset_id=CASE WHEN base_asset_id IS NOT :base_asset_id OR
                        back_base_asset_id IS NOT :back_base_asset_id THEN NULL ELSE prepared_asset_id END,
                    garment_instruction=:garment_instruction,revision=revision+1,updated_at=:updated_at
                    WHERE task_id=:task_id AND revision=:expected_revision""",
                    data | {"task_id":task_id,"expected_revision":revision,"updated_at":utc_now()}).rowcount
                return bool(count)

    def delete_task(self,task_id,revision):
        removed_files=[]
        with closing(self.db.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            task=conn.execute("SELECT task_id,prepared_asset_id FROM design_task WHERE task_id=? AND revision=? AND archived_at IS NULL",
                              (task_id,revision)).fetchone()
            if not task:return False
            if conn.execute("SELECT 1 FROM generation_job WHERE task_id=? AND status IN ('queued','running') LIMIT 1",
                            (task_id,)).fetchone() or conn.execute(
                            "SELECT 1 FROM base_preparation WHERE task_id=? AND status IN ('queued','running') LIMIT 1",
                            (task_id,)).fetchone():
                raise ValueError("TASK_JOB_RUNNING")
            asset_ids={task["prepared_asset_id"]}
            for row in conn.execute("""SELECT guide_asset_id,source_board_asset_id,base_preview_asset_id
                FROM generation_preview WHERE task_id=?""",(task_id,)):
                asset_ids.update(row)
            asset_ids.update(row[0] for row in conn.execute(
                "SELECT image_asset_id FROM design_version WHERE task_id=?",(task_id,)))
            asset_ids.update(row[0] for row in conn.execute(
                "SELECT result_asset_id FROM base_preparation WHERE task_id=?",(task_id,)))
            conn.execute("DELETE FROM placement_symmetry WHERE task_id=?",(task_id,))
            conn.execute("DELETE FROM placement WHERE task_id=?",(task_id,))
            conn.execute("""DELETE FROM refine_region WHERE preview_id IN
                (SELECT preview_id FROM generation_preview WHERE task_id=?)""",(task_id,))
            for row in conn.execute("SELECT version_id FROM design_version WHERE task_id=? ORDER BY version_number DESC",
                                    (task_id,)).fetchall():
                conn.execute("DELETE FROM design_version WHERE version_id=?",(row[0],))
            conn.execute("DELETE FROM generation_job WHERE task_id=?",(task_id,))
            conn.execute("DELETE FROM generation_preview WHERE task_id=?",(task_id,))
            conn.execute("DELETE FROM base_preparation WHERE task_id=?",(task_id,))
            conn.execute("DELETE FROM design_task WHERE task_id=?",(task_id,))
            for asset_id in asset_ids - {None}:
                asset=conn.execute("SELECT relative_path FROM file_asset WHERE asset_id=?",(asset_id,)).fetchone()
                if not asset:continue
                try:deleted=conn.execute("DELETE FROM file_asset WHERE asset_id=?",(asset_id,)).rowcount
                except sqlite3.IntegrityError:continue  # Another record still needs this file.
                if deleted:removed_files.append(asset["relative_path"])
        failed_files=0
        for path in removed_files:
            try:self.files.remove(path)
            except OSError:failed_files+=1
        return {"files_failed_to_remove":failed_files}

    def list_placements(self,task_id):
        with closing(self.db.connect()) as conn:
            return [dict(r) for r in conn.execute("""SELECT p.*,s.pair_id AS symmetry_pair_id FROM placement p
                LEFT JOIN placement_symmetry s ON p.placement_id IN (s.left_placement_id,s.right_placement_id)
                WHERE p.task_id=? ORDER BY p.target_view,p.z_index,p.created_at""",(task_id,))]

    def insert_placement(self,data):
        with closing(self.db.connect()) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                data=data|{"display_no":conn.execute("SELECT COALESCE(MAX(display_no),0)+1 FROM placement WHERE task_id=?",
                    (data["task_id"],)).fetchone()[0]}
                conn.execute("""INSERT INTO placement(placement_id,task_id,region_id,target_view,x,y,w,h,mode,scope,
                    instruction,z_index,rotation_deg,feature_group_id,display_no,body_side,created_at,updated_at)
                    VALUES(:placement_id,:task_id,:region_id,:target_view,:x,:y,:w,:h,:mode,:scope,
                    :instruction,:z_index,:rotation_deg,:feature_group_id,:display_no,:body_side,:created_at,:updated_at)""",data)
                conn.execute("UPDATE design_task SET revision=revision+1,updated_at=? WHERE task_id=?",(utc_now(),data["task_id"]))

    def get_placement(self,task_id,placement_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT p.*,s.pair_id AS symmetry_pair_id FROM placement p
                LEFT JOIN placement_symmetry s ON p.placement_id IN (s.left_placement_id,s.right_placement_id)
                WHERE p.task_id=? AND p.placement_id=?""",(task_id,placement_id)).fetchone()
            return dict(row) if row else None

    def insert_symmetric_placements(self,pair_id,first,second):
        sql="""INSERT INTO placement(placement_id,task_id,region_id,target_view,x,y,w,h,mode,scope,
            instruction,z_index,rotation_deg,feature_group_id,display_no,body_side,created_at,updated_at)
            VALUES(:placement_id,:task_id,:region_id,:target_view,:x,:y,:w,:h,:mode,:scope,
            :instruction,:z_index,:rotation_deg,:feature_group_id,:display_no,:body_side,:created_at,:updated_at)"""
        with closing(self.db.connect()) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                number=conn.execute("SELECT COALESCE(MAX(display_no),0)+1 FROM placement WHERE task_id=?",
                    (first["task_id"],)).fetchone()[0]
                first=first|{"display_no":number}
                second=second|{"display_no":number}
                conn.execute(sql,first)
                conn.execute(sql,second)
                conn.execute("""INSERT INTO placement_symmetry(pair_id,task_id,left_placement_id,right_placement_id,created_at)
                    VALUES(?,?,?,?,?)""",(pair_id,first["task_id"],first["placement_id"],second["placement_id"],first["created_at"]))
                conn.execute("UPDATE design_task SET revision=revision+1,updated_at=? WHERE task_id=?",(utc_now(),first["task_id"]))

    def insert_placement_group(self,rows,pairs):
        sql="""INSERT INTO placement(placement_id,task_id,region_id,target_view,x,y,w,h,mode,scope,
            instruction,z_index,rotation_deg,feature_group_id,display_no,body_side,created_at,updated_at)
            VALUES(:placement_id,:task_id,:region_id,:target_view,:x,:y,:w,:h,:mode,:scope,
            :instruction,:z_index,:rotation_deg,:feature_group_id,:display_no,:body_side,:created_at,:updated_at)"""
        with closing(self.db.connect()) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                number=conn.execute("SELECT COALESCE(MAX(display_no),0)+1 FROM placement WHERE task_id=?",
                    (rows[0]["task_id"],)).fetchone()[0]
                for row in rows:conn.execute(sql,row|{"display_no":number})
                for pair_id,left,right in pairs:
                    conn.execute("""INSERT INTO placement_symmetry(pair_id,task_id,left_placement_id,right_placement_id,created_at)
                        VALUES(?,?,?,?,?)""",(pair_id,rows[0]["task_id"],left,right,rows[0]["created_at"]))
                conn.execute("UPDATE design_task SET revision=revision+1,updated_at=? WHERE task_id=?",
                    (utc_now(),rows[0]["task_id"]))

    def update_placement(self,task_id,placement_id,revision,data):
        with closing(self.db.connect()) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                pair=conn.execute("""SELECT pair_id,left_placement_id,right_placement_id FROM placement_symmetry
                    WHERE task_id=? AND (left_placement_id=? OR right_placement_id=?)""",(task_id,placement_id,placement_id)).fetchone()
                count=conn.execute("""UPDATE placement SET region_id=:region_id,target_view=:target_view,x=:x,y=:y,w=:w,h=:h,
                    mode=:mode,scope=:scope,instruction=:instruction,z_index=:z_index,
                    rotation_deg=:rotation_deg,body_side=:body_side,revision=revision+1,
                    updated_at=:updated_at WHERE task_id=:task_id AND placement_id=:placement_id AND revision=:revision""",
                    data | {"task_id":task_id,"placement_id":placement_id,"revision":revision,"updated_at":utc_now()}).rowcount
                if count and pair:
                    other=pair["right_placement_id"] if pair["left_placement_id"]==placement_id else pair["left_placement_id"]
                    rect=mirror_rect({key:data[key] for key in ("x","y","w","h")})
                    conn.execute("""UPDATE placement SET region_id=?,target_view=?,x=?,y=?,w=?,h=?,mode=?,scope=?,
                        instruction=?,z_index=?,rotation_deg=?,body_side=?,revision=revision+1,updated_at=?
                        WHERE placement_id=? AND task_id=?""",
                        (data["region_id"],data["target_view"],rect["x"],rect["y"],rect["w"],rect["h"],
                         data["mode"],data["scope"],data["instruction"],data["z_index"],
                         -data["rotation_deg"],data["body_side"],utc_now(),other,task_id))
                if count:
                    conn.execute("""UPDATE placement SET instruction=?,scope=?,revision=revision+1,updated_at=?
                        WHERE task_id=? AND feature_group_id=(SELECT feature_group_id FROM placement
                        WHERE placement_id=?) AND placement_id<>? AND
                        placement_id NOT IN (SELECT CASE WHEN left_placement_id=? THEN right_placement_id
                            ELSE left_placement_id END FROM placement_symmetry WHERE task_id=? AND
                            (left_placement_id=? OR right_placement_id=?))""",
                        (data["instruction"],data["scope"],utc_now(),task_id,placement_id,placement_id,
                         placement_id,task_id,placement_id,placement_id))
                if count:conn.execute("UPDATE design_task SET revision=revision+1,updated_at=? WHERE task_id=?",(utc_now(),task_id))
                return bool(count)

    def unlink_symmetric_placements(self,task_id,placement_id,revision):
        with closing(self.db.connect()) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                current=conn.execute("SELECT revision FROM placement WHERE placement_id=? AND task_id=?",(placement_id,task_id)).fetchone()
                if not current or current["revision"]!=revision:return False
                pair=conn.execute("""SELECT pair_id,left_placement_id,right_placement_id FROM placement_symmetry
                    WHERE task_id=? AND (left_placement_id=? OR right_placement_id=?)""",(task_id,placement_id,placement_id)).fetchone()
                if not pair:return False
                conn.execute("DELETE FROM placement_symmetry WHERE pair_id=?",(pair["pair_id"],))
                conn.execute("""UPDATE placement SET revision=revision+1,updated_at=?
                    WHERE placement_id IN (?,?)""",(utc_now(),pair["left_placement_id"],pair["right_placement_id"]))
                conn.execute("UPDATE design_task SET revision=revision+1,updated_at=? WHERE task_id=?",(utc_now(),task_id))
                return True

    def delete_placement(self,task_id,placement_id,revision):
        with closing(self.db.connect()) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                current=conn.execute("SELECT revision FROM placement WHERE task_id=? AND placement_id=?",(task_id,placement_id)).fetchone()
                if not current or current["revision"]!=revision:return False
                pair=conn.execute("""SELECT left_placement_id,right_placement_id FROM placement_symmetry
                    WHERE task_id=? AND (left_placement_id=? OR right_placement_id=?)""",
                    (task_id,placement_id,placement_id)).fetchone()
                if pair:
                    partner=(pair["right_placement_id"] if pair["left_placement_id"]==placement_id
                             else pair["left_placement_id"])
                    conn.execute("""DELETE FROM placement_symmetry WHERE task_id=? AND
                        (left_placement_id=? OR right_placement_id=?)""",(task_id,placement_id,placement_id))
                    conn.execute("UPDATE placement SET revision=revision+1,updated_at=? WHERE placement_id=?",
                                 (utc_now(),partner))
                count=conn.execute("DELETE FROM placement WHERE task_id=? AND placement_id=? AND revision=?",(task_id,placement_id,revision)).rowcount
                if count:conn.execute("UPDATE design_task SET revision=revision+1,updated_at=? WHERE task_id=?",(utc_now(),task_id))
                return bool(count)
