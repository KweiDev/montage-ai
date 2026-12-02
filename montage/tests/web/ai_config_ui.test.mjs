import test from 'node:test';
import assert from 'node:assert/strict';
import {loadGeneration,settingsPage,generationPanel,availableConfigs} from '../../apps/web/stage4_generation.js';

test('saved roles control which configurations appear in generation',async()=>{
  const configs=[
    {config_id:'prep',provider_id:'prep',service_id:'openai',display_name:'转化模型',
      model_id:'model-a',configured:true,enabled:true,roles:['prepare'],defaults:['prepare']},
    {config_id:'all',provider_id:'all',service_id:'openai',display_name:'通用模型',
      model_id:'model-b',configured:true,enabled:true,
      roles:['prepare','generate','refine'],defaults:['generate','refine']},
    {config_id:'off',provider_id:'off',service_id:'openai',display_name:'停用模型',
      model_id:'model-c',configured:true,enabled:false,roles:['generate'],defaults:[]},
  ];
  const original=globalThis.fetch;
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>configs});
  try{
    await loadGeneration(null);
    assert.deepEqual(availableConfigs('prepare').map(x=>x.config_id),['prep','all']);
    assert.deepEqual(availableConfigs('generate').map(x=>x.config_id),['all']);
    const html=generationPanel({task_id:'task',base_asset_id:'base'},'',true);
    assert.match(html,/通用模型/);
    assert.doesNotMatch(html,/转化模型|停用模型/);
    assert.match(settingsPage(),/成衣转化/);
    assert.match(settingsPage(),/设为效果图微调默认/);
  }finally{globalThis.fetch=original;}
});
