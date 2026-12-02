import test from 'node:test';
import assert from 'node:assert/strict';
import {bindRefineCanvas,generationAction,generationInput,generationPanel,generationResultPanel,loadGeneration}
  from '../../apps/web/stage4_generation.js';

test('zoomed refine selection reaches the request preview at the same image coordinates',async()=>{
  const previousFetch=globalThis.fetch,previousDocument=globalThis.document;
  const task={task_id:'task-refine',base_asset_id:'base'};
  const version={version_id:'version-refine',version_number:1,operation:'generate',width:2000,height:1000};
  const config={config_id:'refine-config',provider_id:'refine-config',service_id:'volcengine',
    display_name:'图像模型',model_id:'doubao-seedream-5-5-test',configured:true,enabled:true,
    roles:['refine'],defaults:['refine']};
  let submitted=null,draft=null;
  globalThis.fetch=async(url,options={})=>{
    if(url==='/api/v1/providers')return {ok:true,status:200,json:async()=>[config]};
    if(url.endsWith('/results'))return {ok:true,status:200,json:async()=>[version]};
    if(url.endsWith('/refine-previews')){
      submitted=JSON.parse(options.body);
      return {ok:true,status:200,json:async()=>({preview_id:'preview-1',input_hash:'hash',
        operation:'refine',provider_id:config.provider_id,model_id:config.model_id,
        reference_mode:'seedream_bbox',warnings:[],assets:{},prompt_text:'A: 选框位置'})};
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  const image={complete:true,naturalWidth:2000,getBoundingClientRect:()=>
    ({left:50,top:20,width:1300,height:650})};
  const stage={
    querySelector:selector=>selector==='img'?image:selector==='.refine-draft'?draft:null,
    append:node=>{draft=node;},setPointerCapture:()=>{},hasPointerCapture:()=>true,
    releasePointerCapture:()=>{}
  };
  globalThis.document={getElementById:id=>id==='refine-stage'?stage:null,
    createElement:()=>({className:'',style:{cssText:''},dataset:{},innerHTML:'',
      classList:{remove:()=>{draft=null;}},remove:()=>{draft=null;}})};
  const target={closest:()=>null,classList:{contains:()=>false}};
  try{
    await loadGeneration(task.task_id);
    await generationAction('generation-start-refine',{dataset:{id:version.version_id}},task,()=>{},()=>{});
    bindRefineCanvas();
    const boxes=[
      {from:[310,150],to:[830,410],rect:{x:.2,y:.2,w:.4,h:.4}},
      {from:[180,280],to:[310,345],rect:{x:.1,y:.4,w:.1,h:.1}},
      {from:[700,475],to:[960,540],rect:{x:.5,y:.7,w:.2,h:.1}},
      {from:[960,85],to:[1090,150],rect:{x:.7,y:.1,w:.1,h:.1}},
    ];
    for(const [index,box] of boxes.entries()){
      const pointerId=index+1;
      stage.onpointerdown({button:0,pointerId,clientX:box.from[0],clientY:box.from[1],
        target,preventDefault:()=>{}});
      stage.onpointermove({pointerId,clientX:box.to[0],clientY:box.to[1]});
      stage.onpointerup({pointerId});
      generationInput({target:{classList:{contains:name=>name==='refine-instruction'},
        dataset:{index:String(index)},value:`只调整 ${String.fromCharCode(65+index)} 区`}});
    }
    const before=generationResultPanel();
    assert.match(before,/left:20%;top:20%;width:40%;height:40%/);
    assert.match(before,/aspect-ratio:2000\/1000/);
    await generationAction('generation-tab',{dataset:{mode:'collage'}},task,()=>{},()=>{});
    await generationAction('generation-tab',{dataset:{mode:'result'}},task,()=>{},()=>{});
    assert.equal(generationResultPanel(),before);
    await generationAction('generation-refine-preview',{},task,()=>{},()=>{});
    assert.equal(submitted.regions.length,4);
    for(const [index,box] of boxes.entries()){
      assert.equal(submitted.regions[index].instruction,
        `只调整 ${String.fromCharCode(65+index)} 区`);
      for(const [key,value] of Object.entries(box.rect))
        assert.ok(Math.abs(submitted.regions[index].rect[key]-value)<1e-9,`${index}:${key}`);
    }
    assert.match(generationPanel(task),/请求预览 · 尚未调用 AI/);
    assert.equal(generationResultPanel(),before);
  }finally{globalThis.fetch=previousFetch;globalThis.document=previousDocument;}
});
