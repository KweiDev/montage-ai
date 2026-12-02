"""Service-level acceptance for linked two-view work; no network or real image API."""
import io
import time

from PIL import Image

from montage.apps.api.main import create_app
from montage.packages.ai_gateway.transport import GatewayError
from montage.packages.application.generation import GenerationError
from montage.packages.application.preparation import PreparationService


def png(colour):
    stream=io.BytesIO();Image.new('RGB',(400,400),colour).save(stream,format='PNG')
    return stream.getvalue()


def task_body(base_id,back_id=None):
    return {'name':'双面卫衣','category':'sweatshirt','gender':'unisex','age_band':'small',
            'launch_season':'winter','view_mode':'front_back','base_asset_id':base_id,
            'back_base_asset_id':back_id,'garment_instruction':''}


def test_preparation_records_provider_429_reason():
    class Repository:
        def __init__(self):self.error_code=None
        def mark_running(self,preparation_id):pass
        def finish(self,preparation_id,content=None,error_code=None):self.error_code=error_code
    class Gateway:
        def generate(self,*args):
            raise GatewayError('PROVIDER_REJECTED_429',provider_code='SetLimitExceeded')
    service=PreparationService.__new__(PreparationService)
    service.repo=Repository()
    service.generation=type('Generation',(),{'gateway':Gateway()})()
    service._run('job',{'provider_id':'volcengine','model_id':'model',
                        'endpoint_profile':'volcengine','base_url':None},
                 'fake-key','prompt',[png('red')],False)
    assert service.repo.error_code=='PROVIDER_REJECTED_429:SetLimitExceeded'


def test_template_back_and_linked_group(tmp_path):
    app=create_app(tmp_path,8765,'test');design=app.state.design
    base=next(b for b in design.list_bases() if b['category']=='sweatshirt' and not b['hooded'])
    assert base['back_asset_url']==f"/api/v1/library/bases/{base['base_asset_id']}/back-asset"
    front,_=design.base_asset(base['base_asset_id'])
    back,_=design.template_back_asset(base['base_asset_id'])
    assert front!=back
    old=design.create_task(task_body(base['base_asset_id']) | {'name':'旧单面款式','view_mode':'front'})
    upgraded=design.update_task(old['task_id'],old['revision'],task_body(base['base_asset_id']))
    assert upgraded['view_mode']=='front_back'
    image=design.media.upload(png('blue'))
    region=design.create_region(image['image_id'],{'category':'cuff','label':'蓝袖口',
        'rect':{'x':.1,'y':.1,'w':.5,'h':.5}})
    task=design.create_task(task_body(base['base_asset_id']))
    group=design.create_placement_group(task['task_id'],{'region_id':region['region_id'],
        'target_view':'front','rect':{'x':.1,'y':.5,'w':.15,'h':.1},
        'mode':'detail','scope':'region','instruction':'保持蓝色','rotation_deg':20},True,True)
    instances=group['placements']
    assert len(instances)==4
    assert {p['target_view'] for p in instances}=={'front','back'}
    assert len({p['display_no'] for p in instances})==1
    assert len({p['feature_group_id'] for p in instances})==1
    assert sorted(p['rotation_deg'] for p in instances)==[-20,-20,20,20]
    first=instances[0]
    design.update_placement(task['task_id'],first['placement_id'],first['revision'],{
        'region_id':region['region_id'],'target_view':'front','rect':first['rect'],
        'mode':'detail','scope':'region','instruction':'改为红色','rotation_deg':30})
    updated=design.get_task(task['task_id'])['placements']
    assert all(p['instruction']=='改为红色' for p in updated)
    assert sorted(p['rotation_deg'] for p in updated)==[-30,-20,20,30]
    victim=next(p for p in updated if p['target_view']=='back')
    design.delete_placement(task['task_id'],victim['placement_id'],victim['revision'])
    remaining=design.get_task(task['task_id'])['placements']
    assert len(remaining)==3 and all(p['instruction']=='改为红色' for p in remaining)
    fabric=design.create_region(image['image_id'],{'category':'fabric','label':'蓝色底布',
        'rect':{'x':.1,'y':.1,'w':.5,'h':.5}})
    fabric_group=design.create_placement_group(task['task_id'],{'region_id':fabric['region_id'],
        'target_view':'front','rect':{'x':.3,'y':.3,'w':.2,'h':.2},
        'mode':'fabric','scope':'whole','instruction':'保持原纹理'},False,True)
    assert {p['target_view'] for p in fabric_group['placements']}=={'front','back'}
    preview=app.state.generation.create_preview(task['task_id'],'openai','test-model')
    assert 'feature_group=' in preview['prompt_text']
    base_path,_=app.state.generation.preview_asset(preview['preview_id'],preview['assets']['base']['asset_id'])
    with Image.open(base_path) as sheet:assert sheet.size==(2048,1024)


def test_garment_photos_need_approved_flat_base(tmp_path):
    app=create_app(tmp_path,8765,'test');design=app.state.design
    def garment(colour,label):
        image=design.media.upload(png(colour))
        return design.create_region(image['image_id'],{'category':'garment','label':label,
            'rect':{'x':0,'y':0,'w':1,'h':1}})['region_id']
    task=design.create_task(task_body(garment('red','正面'),garment('blue','反面')))
    try:app.state.generation.create_preview(task['task_id'],'openai','test-model')
    except GenerationError as error:assert error.code=='GARMENT_PREPARATION_REQUIRED'
    else:raise AssertionError('Unapproved garment photo must not generate')

    class Vault:
        def __init__(self):self.values={}
        def set_password(self,service,name,value):self.values[name]=value
        def get_password(self,service,name):return self.values.get(name)
    class Gateway:
        def __init__(self):self.calls=[]
        def generate(self,*args):
            self.calls.append(args)
            sheet=Image.new('RGB',(2048,1024),'white')
            sheet.paste(Image.new('RGB',(1024,1024),'red'),(0,0))
            sheet.paste(Image.new('RGB',(1024,1024),'blue'),(1024,0))
            stream=io.BytesIO();sheet.save(stream,format='PNG');return stream.getvalue()
    generation=app.state.generation;generation.vault=Vault();generation.gateway=Gateway()
    generation.configure_provider('openai','test-model','test-key')
    prep=app.state.preparation
    started=prep.start(task['task_id'],'openai','test-model')
    for _ in range(100):
        status=prep.status(task['task_id'])
        if status['status'] not in ('queued','running'):break
        time.sleep(.05)
    assert status['status']=='succeeded',status
    assert len(generation.gateway.calls)==1
    assert len(generation.gateway.calls[0][3])==2
    assert 'separate styling accessories' in generation.gateway.calls[0][2]
    prep.accept(task['task_id'],started['preparation_id'])
    assert prep.status(task['task_id'])['accepted']
    with Image.open(io.BytesIO(prep.accepted_view(task['task_id'],'back'))) as image:
        assert image.getpixel((512,512))==(0,0,255)
    preview=generation.create_preview(task['task_id'],'openai','test-model')
    path,_=generation.preview_asset(preview['preview_id'],preview['assets']['base']['asset_id'])
    with Image.open(path) as image:assert image.size==(2048,1024)
    front_only=design.create_task(task_body(task['base_asset_id']))
    assert prep.status(front_only['task_id'])['status']=='idle'
    started=prep.start(front_only['task_id'],'openai','test-model')
    for _ in range(100):
        inferred=prep.status(front_only['task_id'])
        if inferred['status'] not in ('queued','running'):break
        time.sleep(.05)
    assert inferred['status']=='succeeded' and inferred['inferred_back']
    assert len(generation.gateway.calls[-1][3])==1
    assert 'No back photograph is supplied' in generation.gateway.calls[-1][2]
    prep.accept(front_only['task_id'],started['preparation_id'])
