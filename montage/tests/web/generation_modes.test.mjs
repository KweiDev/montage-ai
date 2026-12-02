import test from 'node:test';
import assert from 'node:assert/strict';
import {generationAction,generationPanel,generationResultPanel,loadGeneration} from '../../apps/web/stage4_generation.js';

test('collage and result refinement show only their own controls',async()=>{
  const previousFetch=globalThis.fetch;
  const previousDocument=globalThis.document;
  const version={version_id:'version-1',version_number:1,operation:'generate',width:1600,height:800};
  const newer={...version,version_id:'version-2',version_number:2,operation:'refine'};
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>
    url==='/api/v1/providers'?[]:url.endsWith('/results')?[newer,version]:[]});
  globalThis.document={getElementById:()=>null};
  const task={task_id:'task-1',base_asset_id:'base-1'};
  try{
    await loadGeneration(task.task_id);
    assert.match(generationPanel(task),/微调当前版本/);
    assert.match(generationPanel(task),/导出当前版本/);
    assert.doesNotMatch(generationResultPanel(),/generation-start-refine|generation-regenerate|generation-download/);
    await generationAction('generation-start-refine',{dataset:{id:newer.version_id}},task,()=>{},()=>{});
    const refining=generationPanel(task);
    assert.match(refining,/微调当前版本/);
    assert.ok(refining.indexOf('导出当前版本')<refining.indexOf('微调当前版本'));
    assert.doesNotMatch(refining,/成衣要求与图像生成/);
    await generationAction('generation-select-version',{dataset:{id:version.version_id}},task,()=>{},()=>{});
    assert.match(generationResultPanel(),/data-version-id="version-1"/);
    assert.match(generationResultPanel(),/data-asset="\/api\/v1\/result-versions\/version-1\/asset"/);
    assert.doesNotMatch(generationResultPanel(),/data-asset="\/api\/v1\/result-versions\/version-2\/asset"/);
    assert.match(generationPanel(task),/data-format="png" data-id="version-1"/);
    await generationAction('generation-tab',{dataset:{mode:'collage'}},task,()=>{},()=>{});
    const collage=generationPanel(task);
    assert.match(collage,/成衣要求与图像生成/);
    assert.doesNotMatch(collage,/微调当前版本/);
  }finally{
    globalThis.fetch=previousFetch;
    globalThis.document=previousDocument;
  }
});
