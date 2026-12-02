"""Synthetic garment references exercise normalization with a fake image API."""

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import io
import time

from montage.apps.api.main import create_app


HOST="http://127.0.0.1:8765"


def synthetic_source(filename):
    """Create illustrative test inputs without storing personal photos in the repo."""
    image = Image.new("RGB", (1200, 1600), "#f4f5f3")
    draw = ImageDraw.Draw(image)
    if filename == "source_2.jpg":
        draw.polygon([(390, 160), (480, 105), (720, 105), (810, 160),
                      (865, 360), (980, 410), (1090, 960), (920, 1010),
                      (825, 710), (820, 1410), (380, 1410), (375, 710),
                      (280, 1010), (110, 960), (220, 410), (335, 360)],
                     fill="#8e3455", outline="#632940", width=9)
        draw.arc((390, 90, 810, 480), 0, 180, fill="#632940", width=15)
        draw.line((570, 275, 560, 650), fill="#d9b7c0", width=9)
        draw.line((630, 275, 640, 650), fill="#d9b7c0", width=9)
        draw.rounded_rectangle((420, 780, 780, 1060), radius=35,
                               outline="#632940", width=8)
    elif filename == "source_1.jpg":
        draw.rounded_rectangle((230, 430, 970, 1150), radius=170,
                               fill="#b8d9e7", outline="#587489", width=12)
        draw.polygon([(340, 480), (410, 290), (520, 470)], fill="#b8d9e7")
        draw.polygon([(680, 470), (790, 290), (860, 480)], fill="#b8d9e7")
        draw.ellipse((440, 700, 510, 770), fill="#345068")
        draw.ellipse((690, 700, 760, 770), fill="#345068")
        draw.polygon([(565, 805), (635, 805), (600, 860)], fill="#df8d97")
    elif filename == "source_3.jpg":
        for y in range(430, 1160, 80):
            draw.rectangle((190, y, 1010, y + 35), fill="#9dc4d7")
        draw.rounded_rectangle((260, 665, 940, 905), radius=45,
                               fill="#f4f5f3", outline="#53758a", width=8)
        draw.text((440, 760), "MONTAGE", fill="#345068", stroke_width=1)
    else:
        raise ValueError(filename)
    result = io.BytesIO()
    image.save(result, format="JPEG", quality=90)
    return result.getvalue()


def test_designer_conversion_case_reaches_local_request_preview(tmp_path):
    app=create_app(tmp_path,8765,"case")
    with TestClient(app,base_url=HOST) as client:
        token=client.post("/api/v1/session",json={"bootstrap_nonce":"case"}).json()["token"]
        headers={"Authorization":"Bearer "+token,"Origin":HOST}

        def mark(filename,category,rect):
            content=synthetic_source(filename)
            uploaded=client.post("/api/v1/uploads",headers=headers,
                files={"file":(filename,content,"image/jpeg")})
            assert uploaded.status_code==201,uploaded.text
            image_id=uploaded.json()["image_id"]
            region=client.post(f"/api/v1/images/{image_id}/regions",headers=headers,
                json={"category":category,"label":filename,"rect":rect})
            assert region.status_code==201,region.text
            return region.json()

        # Source 2 is the hoodie, source 1 is a patch, and source 3 is lettering.
        garment=mark("source_2.jpg","garment",{"x":.1,"y":.04,"w":.83,"h":.89})
        patch=mark("source_1.jpg","trim",{"x":.16,"y":.4,"w":.75,"h":.48})
        letters=mark("source_3.jpg","pattern",{"x":.19,"y":.44,"w":.65,"h":.44})
        bases=client.get("/api/v1/library/bases",headers=headers).json()
        base=next(x for x in bases if x["kind"]=="garment" and x["label"]=="source_2.jpg")
        assert base["base_asset_id"]
        task=client.post("/api/v1/style-tasks",headers=headers,json={
            "name":"转化案例单色检查","category":"sweatshirt","gender":"unisex",
            "age_band":"medium","launch_season":"spring_autumn","view_mode":"front",
            "base_asset_id":base["base_asset_id"],
            "garment_instruction":"以选中的卫衣为基础，只添加缝在衣身上的局部装饰，不添加挎包。"})
        assert task.status_code==201,task.text
        task_id=task.json()["task_id"]
        blocked=client.post(f"/api/v1/style-tasks/{task_id}/generation-previews",headers=headers,
            json={"provider_id":"openai","model_id":"user-selected-image-model"})
        assert blocked.status_code==409 and blocked.json()["code"]=="GARMENT_PREPARATION_REQUIRED"
        class Vault:
            def __init__(self):self.keys={}
            def set_password(self,service,name,value):self.keys[name]=value
            def get_password(self,service,name):return self.keys.get(name)
        class Gateway:
            def generate(self,*args):
                content=io.BytesIO();Image.new("RGB",(1024,1024),"#eee9e1").save(content,format="PNG")
                return content.getvalue()
        app.state.generation.vault=Vault();app.state.generation.gateway=Gateway()
        configured=client.put('/api/v1/providers/openai',headers=headers,json={
            'model_id':'user-selected-image-model','api_key':'local-test-key'})
        assert configured.status_code==200,configured.text
        started=client.post(f'/api/v1/style-tasks/{task_id}/base-preparation',headers=headers,json={
            'provider_id':'openai','model_id':'user-selected-image-model'})
        assert started.status_code==201,started.text
        preparation_id=started.json()['preparation_id']
        for _ in range(100):
            status=client.get(f'/api/v1/style-tasks/{task_id}/base-preparation',headers=headers).json()
            if status['status'] not in ('queued','running'):break
            time.sleep(.05)
        assert status['status']=='succeeded',status
        approved=client.post(f'/api/v1/style-tasks/{task_id}/base-preparation/{preparation_id}/accept',
            headers=headers)
        assert approved.status_code==200,approved.text
        for region,rect in ((patch,{"x":.45,"y":.43,"w":.16,"h":.18}),
                            (letters,{"x":.38,"y":.6,"w":.28,"h":.13})):
            placed=client.post(f"/api/v1/style-tasks/{task_id}/placements",headers=headers,
                json={"region_id":region["region_id"],"target_view":"front",
                      "rect":rect,"mode":"detail","scope":"region","instruction":""})
            assert placed.status_code==201,placed.text
        preview=client.post(f"/api/v1/style-tasks/{task_id}/generation-previews",headers=headers,
            json={"provider_id":"openai","model_id":"user-selected-image-model"})
        assert preview.status_code==201,preview.text
        body=preview.json()
        assert "Exactly ONE colourway" in body["prompt_text"]
        assert "P1:" in body["prompt_text"] and "P2:" in body["prompt_text"]
        assert "separate scarves or bags" in body["prompt_text"]
        assert set(body["assets"])=={"base","guide","source_board"}
        for asset in body["assets"].values():
            response=client.get(asset["url"],headers=headers)
            assert response.status_code==200
            with Image.open(io.BytesIO(response.content)) as image:
                assert image.width>=1024
        assert client.get("/api/v1/providers",headers=headers).json()[0]['configured']
