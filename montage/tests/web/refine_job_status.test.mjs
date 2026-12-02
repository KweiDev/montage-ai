import test from 'node:test';
import assert from 'node:assert/strict';
import {generationAction,generationPanel,loadGeneration} from '../../apps/web/stage4_generation.js';

test('refine submission shows queued, running, and completed progress',async()=>{
  const previousFetch=globalThis.fetch,previousDocument=globalThis.document;
  const task={task_id:'task-status',base_asset_id:'base'};
  const version={version_id:'version-1',version_number:1,operation:'generate',width:1600,height:800};
  const config={config_id:'refine-config',provider_id:'refine-config',service_id:'volcengine',
    display_name:'图像模型',model_id:'image-model',configured:true,enabled:true,
    roles:['refine'],defaults:['refine']};
  const statusNode={textContent:'',parentElement:{dataset:{}}};
  let polls=0,finishRender;
  const rendered=new Promise(resolve=>{finishRender=resolve;});
  globalThis.document={getElementById:id=>id==='refine-job-status'?statusNode:null};
  globalThis.fetch=async(url,options={})=>{
    let body;
    if(url==='/api/v1/providers')body=[config];
    else if(url.endsWith('/results'))body=[version];
    else if(url.endsWith('/refine-previews'))body={preview_id:'preview-1',input_hash:'hash',
      operation:'refine',provider_id:config.provider_id,model_id:config.model_id,
      reference_mode:'seedream_bbox',warnings:[],assets:{},prompt_text:'微调要求'};
    else if(url==='/api/v1/generation-jobs'&&options.method==='POST')body={
      job_id:'job-1',operation:'refine',status:'queued'};
    else if(url==='/api/v1/generation-jobs/job-1')body={
      job_id:'job-1',operation:'refine',status:++polls===1?'running':'succeeded'};
    else throw new Error(`Unexpected request: ${url}`);
    return {ok:true,status:200,json:async()=>body};
  };
  try{
    await loadGeneration(task.task_id);
    await generationAction('generation-start-refine',{dataset:{id:version.version_id}},task,()=>{},()=>{});
    assert.match(generationPanel(task),/<summary class="button primary">导出当前版本/);
    await generationAction('generation-refine-preview',{},task,()=>{},()=>{});
    await generationAction('generation-submit',{},task,()=>finishRender(generationPanel(task)),()=>{});
    assert.match(generationPanel(task),/微调进度[\s\S]*请求已提交，等待处理/);
    await new Promise((resolve,reject)=>{
      const until=Date.now()+1600;
      const check=()=>statusNode.textContent.includes('正在调用图像 API')?resolve():
        Date.now()>until?reject(new Error('Running status was not shown')):setTimeout(check,20);
      check();
    });
    assert.equal(statusNode.parentElement.dataset.status,'running');
    const finished=await Promise.race([rendered,new Promise((_,reject)=>
      setTimeout(()=>reject(new Error('Completion status was not shown')),3000))]);
    assert.match(finished,/微调完成，新版本已保存/);
  }finally{
    globalThis.fetch=previousFetch;
    globalThis.document=previousDocument;
  }
});
