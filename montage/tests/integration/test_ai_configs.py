"""Multiple configurations, role defaults and credential deletion without paid calls."""
from montage.apps.api.main import create_app
from montage.packages.application.generation import GenerationError
from fastapi.testclient import TestClient
from alembic import command
from alembic.config import Config
from pathlib import Path
import sqlite3
from contextlib import closing
from PIL import Image
import io
from montage.packages.application.preparation import PreparationError


class Vault:
    def __init__(self):self.keys={}
    def get_password(self,service,name):return self.keys.get(name)
    def set_password(self,service,name,value):self.keys[name]=value
    def delete_password(self,service,name):self.keys.pop(name,None)


def test_multiple_configs_roles_defaults_and_delete(tmp_path):
    app=create_app(tmp_path,8765,'config-test')
    generation=app.state.generation;generation.vault=Vault()
    def body(name,roles):
        return {'service_id':'openai','display_name':name,'model_id':'image-model',
                'api_key':'secret','roles':roles,'enabled':True}
    a=generation.save_config(None,body('全部用途',['prepare','generate','refine']))
    b=generation.save_config(None,body('仅转化',['prepare']))
    assert a['config_id']!=b['config_id']
    assert len(generation.providers())==2
    generation.set_default('refine',a['config_id'])
    a=generation.save_config(a['config_id'],body('全部用途',['prepare','generate'])|
                             {'api_key':None},a['revision'])
    assert 'refine' not in a['defaults']
    generation.set_default('prepare',b['config_id'])
    assert 'prepare' in next(x for x in generation.providers()
                             if x['config_id']==b['config_id'])['defaults']
    try:generation.set_default('refine',b['config_id'])
    except GenerationError as error:assert error.code=='CONFIG_NOT_AVAILABLE'
    else:raise AssertionError('A preparation-only config cannot refine')
    disabled=generation.set_config_enabled(b['config_id'],b['revision'],False)
    assert disabled['enabled'] is False and not disabled['defaults']
    generation.delete_config(b['config_id'],disabled['revision'])
    assert generation.vault.get_password('Montage AI',b['config_id']) is None
    assert len(generation.providers())==1


def test_config_http_contract(tmp_path):
    app=create_app(tmp_path,8765,'config-test');app.state.generation.vault=Vault()
    client=TestClient(app,base_url='http://127.0.0.1:8765')
    token=client.post('/api/v1/session',json={'bootstrap_nonce':'config-test'}).json()['token']
    headers={'Authorization':'Bearer '+token,'Origin':'http://127.0.0.1:8765'}
    body={'service_id':'openai','display_name':'工作模型','model_id':'image-model',
          'api_key':'test-key','roles':['prepare','generate','refine'],'enabled':True}
    saved=client.post('/api/v1/ai-configs',json=body,headers=headers)
    assert saved.status_code==201,saved.text
    config=saved.json()
    assert config['configured'] and 'api_key' not in saved.text
    changed=client.put(f"/api/v1/ai-configs/{config['config_id']}",json=body|{'display_name':'新名称','api_key':None},
                       headers=headers|{'If-Match':str(config['revision'])})
    assert changed.status_code==200,changed.text
    assert changed.json()['display_name']=='新名称'
    assert client.get('/api/v1/ai-configs',headers=headers).json()[0]['config_id']==config['config_id']


def test_existing_provider_configuration_migrates(tmp_path):
    project=Path(__file__).resolve().parents[2]
    cfg=Config(str(project/'alembic.ini'))
    cfg.set_main_option('script_location',str(project/'packages'/'persistence'/'migrations'))
    cfg.set_main_option('sqlalchemy.url','sqlite:///'+str((tmp_path/'montage.sqlite3').resolve()).replace('\\','/'))
    command.upgrade(cfg,'0005_two_view_workspace')
    with closing(sqlite3.connect(str(tmp_path/'montage.sqlite3'))) as conn, conn:
        conn.execute("""INSERT INTO provider_config(provider_id,model_id,credential_ref,enabled,
            updated_at,endpoint_profile,revision) VALUES('openai','legacy-model','montage:openai',1,
            '2026-01-01T00:00:00Z','openai',1)""")
    command.upgrade(cfg,'head')
    app=create_app(tmp_path,8765,'migration-test');generation=app.state.generation
    generation.vault=Vault();generation.vault.set_password('Montage AI','openai','test-key')
    saved=next(x for x in generation.providers() if x['config_id']=='openai')
    assert saved['model_id']=='legacy-model' and saved['configured']
    assert set(saved['roles'])=={'prepare','generate','refine'}


def test_preparation_rejects_config_without_prepare_role(tmp_path):
    app=create_app(tmp_path,8765,'role-test');app.state.generation.vault=Vault()
    data=io.BytesIO();Image.new('RGB',(120,120),'red').save(data,format='PNG')
    image=app.state.design.media.upload(data.getvalue())
    garment=app.state.design.create_region(image['image_id'],{'category':'garment',
        'label':'成衣','rect':{'x':0,'y':0,'w':1,'h':1}})
    task=app.state.design.create_task({'name':'配置路由测试','category':'sweatshirt',
        'gender':'unisex','age_band':'small','launch_season':'winter',
        'view_mode':'front_back','base_asset_id':garment['region_id'],'garment_instruction':''})
    config=app.state.generation.save_config(None,{'service_id':'openai','display_name':'仅生成',
        'model_id':'image-model','api_key':'secret','roles':['generate'],'enabled':True})
    try:app.state.preparation.start(task['task_id'],config['config_id'],config['model_id'])
    except PreparationError as error:assert error.code=='CONFIG_NOT_AVAILABLE'
    else:raise AssertionError('Generation-only model must not start preparation')
    assert app.state.preparation.status(task['task_id'])['status']=='idle'
