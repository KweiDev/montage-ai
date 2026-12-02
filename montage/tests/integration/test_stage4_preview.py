"""Local Stage 4 preview uses only selected assets and no external provider."""
import io
import time
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image,ImageChops

from montage.apps.api.main import create_app
from montage.packages.image_pipeline.composition import STYLE_REFERENCE_FILES,append_style_reference,style_reference_path

HOST="http://127.0.0.1:8765"


def test_category_style_examples_are_distinct_and_loadable():
    assert len(STYLE_REFERENCE_FILES)==11
    rendered=set()
    for category in STYLE_REFERENCE_FILES:
        source=style_reference_path(category)
        assert source.is_file(),category
        with Image.open(source) as example:
            example.verify()
        board=append_style_reference(None,category)
        with Image.open(io.BytesIO(board)) as image:
            assert image.size==(2048,900)
        rendered.add(__import__('hashlib').sha256(board).hexdigest())
    assert len(rendered)==11


def test_new_categories_use_their_own_style_panel(tmp_path):
    client,headers=setup_client(tmp_path)
    bases=client.get('/api/v1/library/bases',headers=headers).json()
    for category in ('vest','sweater','shirt','other'):
        base=next(x for x in bases if x['category']==(category if category!='other' else 'shirt'))
        task=client.post('/api/v1/style-tasks',json={
            'name':'分类参考','category':category,'gender':'unisex','age_band':'medium',
            'launch_season':'spring_autumn','view_mode':'front_back',
            'base_asset_id':base['base_asset_id'],
            'garment_instruction':'按所选基础服装绘制' if category=='other' else ''},headers=headers)
        assert task.status_code==201,(category,task.text)
        preview=client.post(f"/api/v1/style-tasks/{task.json()['task_id']}/generation-previews",
            json={'provider_id':'openai','model_id':'local-test'},headers=headers)
        assert preview.status_code==201,(category,preview.text)
        result=preview.json()
        board=client.get(result['assets']['source_board']['url'],headers=headers)
        assert board.status_code==200
        with Image.open(io.BytesIO(board.content)) as actual,Image.open(
                io.BytesIO(append_style_reference(None,category))) as expected:
            panel=actual.convert('RGB').crop((0,actual.height-900,2048,actual.height))
            assert ImageChops.difference(panel,expected.convert('RGB')).getbbox() is None


def setup_client(tmp_path):
    app=create_app(tmp_path,8765,"stage4-test")
    client=TestClient(app,base_url=HOST)
    token=client.post("/api/v1/session",json={"bootstrap_nonce":"stage4-test"}).json()["token"]
    return client,{"Authorization":"Bearer "+token,"Origin":HOST}


def test_preview_assets_prompt_and_stale_guard(tmp_path):
    client,headers=setup_client(tmp_path)
    source=io.BytesIO();Image.new("RGB",(400,300),"#b59c91").save(source,format="PNG")
    image=client.post("/api/v1/uploads",files={"file":("cuff.png",source.getvalue(),"image/png")},
        headers=headers).json()
    region=client.post(f"/api/v1/images/{image['image_id']}/regions",json={
        "category":"cuff","label":"袖口","rect":{"x":.15,"y":.2,"w":.4,"h":.4}},headers=headers).json()
    base=next(x for x in client.get("/api/v1/library/bases",headers=headers).json()
              if x["category"]=="sweatshirt")
    task=client.post("/api/v1/style-tasks",json={"name":"样本卫衣","category":"sweatshirt",
        "gender":"unisex","age_band":"small","launch_season":"winter",
        "view_mode":"front_back","base_asset_id":base["base_asset_id"],
        "garment_instruction":"保持宽松轮廓"},headers=headers).json()
    place=client.post(f"/api/v1/style-tasks/{task['task_id']}/placements",json={
        "region_id":region["region_id"],"target_view":"front",
        "rect":{"x":.12,"y":.5,"w":.16,"h":.1},"mode":"detail","scope":"region",
        "instruction":"保持原色"},headers=headers)
    assert place.status_code==201,place.text
    response=client.post(f"/api/v1/style-tasks/{task['task_id']}/generation-previews",
        json={"provider_id":"openai","model_id":"user-model"},headers=headers)
    assert response.status_code==201,response.text
    preview=response.json()
    assert preview["operation"]=="generate" and len(preview["input_hash"])==64
    assert "Exactly ONE colourway" in preview["prompt_text"]
    assert "STYLE EXAMPLE ONLY" in preview["prompt_text"]
    assert "Do not invent cast shadows" in preview["prompt_text"]
    assert "P1:" in preview["prompt_text"]
    assert set(preview["assets"])=={"base","guide","source_board"}
    for entry in preview["assets"].values():
        asset=client.get(entry["url"],headers=headers)
        assert asset.status_code==200 and asset.headers["content-type"]=="image/png"
        with Image.open(io.BytesIO(asset.content)) as image:assert image.width>=1024
    guide=client.get(preview["assets"]["guide"]["url"],headers=headers)
    with Image.open(io.BytesIO(guide.content)) as image:
        assert image.convert("RGB").getpixel((round(.2*1024),round(.55*1024)))==(181,156,145)
    style_board=client.get(preview["assets"]["source_board"]["url"],headers=headers)
    with Image.open(io.BytesIO(style_board.content)) as image:
        assert image.width==2048 and image.height>=1400
        style_panel=image.convert('RGB').crop((100,image.height-800,1948,image.height-80))
        assert ImageChops.difference(style_panel,Image.new('RGB',style_panel.size,'white')).getbbox()
    assert client.get(f"/api/v1/generation-previews/{preview['preview_id']}/assets/{region['region_id']}",
        headers=headers).status_code==404
    assert client.app.state.generation.verify_preview(preview["preview_id"],preview["input_hash"])
    updated=client.patch(f"/api/v1/style-tasks/{task['task_id']}",headers=headers|{"If-Match":str(task["revision"]+1)},
        json={"name":"改名样本卫衣","category":"sweatshirt","gender":"unisex",
              "age_band":"small","launch_season":"winter","view_mode":"front_back",
              "base_asset_id":base["base_asset_id"],"garment_instruction":"保持宽松轮廓"})
    assert updated.status_code==200,updated.text
    from montage.packages.application.generation import GenerationError
    try:client.app.state.generation.verify_preview(preview["preview_id"],preview["input_hash"])
    except GenerationError as exc:assert exc.code=="PREVIEW_STALE"
    else:raise AssertionError("changed task must invalidate preview")
    class Vault:
        values={}
        def set_password(self,service,name,key):self.values[name]=key
        def get_password(self,service,name):return self.values.get(name)
    class Gateway:
        calls=[]
        def generate(self,*args):
            self.calls.append(args)
            output=io.BytesIO();Image.new("RGB",(800,800),"#eac4c0").save(output,format="PNG")
            return output.getvalue()
    generation=client.app.state.generation
    generation.vault=Vault();generation.gateway=Gateway()
    configured=client.put("/api/v1/providers/openai",headers=headers,json={
        "model_id":"user-model","api_key":"test-key-is-never-persisted"})
    assert configured.status_code==200,configured.text
    assert "api_key" not in configured.text
    fresh=client.post(f"/api/v1/style-tasks/{task['task_id']}/generation-previews",
        json={"provider_id":"openai","model_id":"user-model"},headers=headers).json()
    assert fresh["prompt_text"]==preview["prompt_text"]
    key=str(uuid4())
    body={"preview_id":fresh["preview_id"],"input_hash":fresh["input_hash"]}
    first=client.post("/api/v1/generation-jobs",json=body,headers=headers|{"Idempotency-Key":key})
    assert first.status_code==201,first.text
    again=client.post("/api/v1/generation-jobs",json=body,headers=headers|{"Idempotency-Key":key})
    assert again.status_code==201 and again.json()["job_id"]==first.json()["job_id"]
    for _ in range(100):
        state=client.get(f"/api/v1/generation-jobs/{first.json()['job_id']}",headers=headers).json()
        if state["status"] not in ("queued","running"):break
        time.sleep(.02)
    assert state["status"]=="succeeded",state
    assert len(generation.gateway.calls)==1
    versions=client.get(f"/api/v1/style-tasks/{task['task_id']}/results",headers=headers).json()
    assert len(versions)==1 and versions[0]["version_number"]==1
    result=client.get(f"/api/v1/result-versions/{versions[0]['version_id']}/download",headers=headers)
    assert result.status_code==200 and result.content.startswith(b"\x89PNG")
    visible=client.get(f"/api/v1/result-versions/{versions[0]['version_id']}/asset",headers=headers)
    assert visible.status_code==200 and visible.headers['content-type']=='image/png'
    jpeg=client.get(f"/api/v1/result-versions/{versions[0]['version_id']}/download?format=jpg",headers=headers)
    assert jpeg.status_code==200 and jpeg.headers['content-type']=='image/jpeg'
    with Image.open(io.BytesIO(jpeg.content)) as exported:
        assert exported.format=='JPEG' and exported.size==(800,800)
    refined=client.post(f"/api/v1/style-tasks/{task['task_id']}/refine-previews",headers=headers,json={
        "parent_version_id":versions[0]["version_id"],"provider_id":"openai","model_id":"user-model",
        "overall_instruction":"保持版式","regions":[{"rect":{"x":.2,"y":.2,"w":.3,"h":.3},
            "instruction":"袖口改为蓝色"}]}).json()
    assert refined["operation"]=="refine" and "A:" in refined["prompt_text"]
    second=client.post("/api/v1/generation-jobs",headers=headers|{"Idempotency-Key":str(uuid4())},
        json={"preview_id":refined["preview_id"],"input_hash":refined["input_hash"]})
    assert second.status_code==201,second.text
    for _ in range(100):
        state=client.get(f"/api/v1/generation-jobs/{second.json()['job_id']}",headers=headers).json()
        if state["status"] not in ("queued","running"):break
        time.sleep(.02)
    assert state["status"]=="succeeded",state
    assert len(generation.gateway.calls)==2
    versions=client.get(f"/api/v1/style-tasks/{task['task_id']}/results",headers=headers).json()
    assert len(versions)==2 and versions[0]["parent_version_id"]==versions[1]["version_id"]
    configured=client.put("/api/v1/providers/volcengine",headers=headers,json={
        "model_id":"doubao-seedream-5-5-261028","api_key":"local-test-key"})
    assert configured.status_code==200,configured.text
    precise=client.post(f"/api/v1/style-tasks/{task['task_id']}/refine-previews",headers=headers,json={
        "parent_version_id":versions[0]["version_id"],"provider_id":"volcengine",
        "model_id":"doubao-seedream-5-5-261028","overall_instruction":"",
        "regions":[{"rect":{"x":.2,"y":.3,"w":.2,"h":.2},
                    "instruction":"只把框内袖口改为蓝色"}]}).json()
    assert precise["reference_mode"]=="seedream_bbox"
    assert "<bbox>200 300 400 500</bbox>" in precise["prompt_text"]
    assert "Do not add, strengthen, shift or repaint lighting" in precise["prompt_text"]
    assert set(precise["assets"])=={"base","guide"}
    third=client.post("/api/v1/generation-jobs",headers=headers|{"Idempotency-Key":str(uuid4())},
        json={"preview_id":precise["preview_id"],"input_hash":precise["input_hash"]})
    assert third.status_code==201,third.text
    for _ in range(100):
        state=client.get(f"/api/v1/generation-jobs/{third.json()['job_id']}",headers=headers).json()
        if state["status"] not in ("queued","running"):break
        time.sleep(.02)
    assert state["status"]=="succeeded",state
    assert len(generation.gateway.calls[2][3])==1
    assert generation.gateway.calls[2][6]=={"size":"2K","output_format":"png",
                                           "background":"opaque","watermark":False}
    regeneration=client.post(f"/api/v1/style-tasks/{task['task_id']}/generation-previews",
        json={"provider_id":"openai","model_id":"user-model"},headers=headers).json()
    again=client.post("/api/v1/generation-jobs",headers=headers|{"Idempotency-Key":str(uuid4())},
        json={"preview_id":regeneration["preview_id"],"input_hash":regeneration["input_hash"]})
    assert again.status_code==201,again.text
    for _ in range(100):
        state=client.get(f"/api/v1/generation-jobs/{again.json()['job_id']}",headers=headers).json()
        if state["status"] not in ("queued","running"):break
        time.sleep(.02)
    assert state["status"]=="succeeded",state
    versions=client.get(f"/api/v1/style-tasks/{task['task_id']}/results",headers=headers).json()
    assert len(versions)==4 and versions[0]["version_number"]==4
    assert versions[0]["operation"]=="generate"
    assert b"test-key-is-never-persisted" not in (tmp_path/"montage.sqlite3").read_bytes()
    client.close()
