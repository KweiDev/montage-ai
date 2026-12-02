import {api,download} from './stage2_api.js';
import {clamp,rectFromPointer,styleRect} from './stage2_geometry.js';

const state={providers:[],results:[],preview:null,job:null,provider:null,refineProvider:null,
  editingConfig:null,activeResult:null,taskId:null,refining:false,regions:[],overall:'',requestKey:null,
  displayMode:'collage',resultZoom:1};
export const generationDisplayMode=()=>state.displayMode;
export const generationActiveResultId=()=>state.activeResult;
export const generationResultZoom=()=>state.resultZoom;
export function setGenerationResultZoom(value){
  state.resultZoom=clamp(value,.5,4);
  const viewport=document.getElementById('result-viewport');
  const stage=document.getElementById('refine-stage');
  if(!viewport||!stage||!viewport.clientWidth)return;
  const oldWidth=stage.offsetWidth||1,oldHeight=stage.offsetHeight||1;
  const centerX=(viewport.scrollLeft+viewport.clientWidth/2)/oldWidth;
  const centerY=(viewport.scrollTop+viewport.clientHeight/2)/oldHeight;
  stage.style.width=`${Math.max(1,viewport.clientWidth-20)*state.resultZoom}px`;
  viewport.scrollLeft=centerX*stage.offsetWidth-viewport.clientWidth/2;
  viewport.scrollTop=centerY*stage.offsetHeight-viewport.clientHeight/2;
  const label=document.getElementById('result-zoom-value');
  if(label)label.textContent=`${Math.round(state.resultZoom*100)}%`;
}
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const roles={prepare:'成衣转化',generate:'效果图生成',refine:'效果图微调'};
export function availableConfigs(role){return state.providers.filter(p=>p.enabled&&p.configured&&p.roles?.includes(role));}
export function defaultConfig(role){const list=availableConfigs(role);return list.find(p=>p.defaults?.includes(role))||list[0]||null;}

export async function loadGeneration(taskId){
  const taskChanged=state.taskId!==taskId;
  if(taskChanged){
    state.taskId=taskId;state.preview=null;state.job=null;state.refining=false;
    state.regions=[];state.overall='';state.requestKey=null;state.activeResult=null;
    state.displayMode='collage';state.resultZoom=1;
  }
  state.providers=await api('/api/v1/providers');
  state.results=taskId?await api(`/api/v1/style-tasks/${taskId}/results`):[];
  if(taskChanged&&state.results.length){state.displayMode='result';state.refining=true;}
  if(!availableConfigs('generate').some(p=>p.config_id===state.provider))
    state.provider=defaultConfig('generate')?.config_id||null;
  if(!availableConfigs('refine').some(p=>p.config_id===state.refineProvider))
    state.refineProvider=defaultConfig('refine')?.config_id||null;
  if(!state.results.some(v=>v.version_id===state.activeResult))state.activeResult=state.results[0]?.version_id||null;
}

export function clearGenerationPreview(){state.preview=null;state.requestKey=null;}

export function settingsPage(){
  const selected=state.providers.find(p=>p.config_id===state.editingConfig);
  const providerId=selected?.service_id||'openai';
  const needsUrl=providerId==='qwen'||providerId==='custom';
  return `<div class="hero"><div><h1>模型设置</h1><p>一个配置可用于成衣转化、效果图生成和微调；同一服务商也可以保存多个模型。API Key 只保存在本机。</p></div></div>
  <section class="panel"><h2>${selected?'编辑配置':'新增图像配置'}</h2><div class="form-grid">
  <label>配置名称 <span class="required">*</span><input id="setting-name" class="field" value="${esc(selected?.display_name||'')}" placeholder="例如：我的童装绘图模型"></label>
  <label>服务商 <span class="required">*</span><select id="setting-provider" class="field">${[['openai','OpenAI'],['volcengine','豆包 / 火山引擎'],['qwen','千问'],['tencent','腾讯混元'],['xai','xAI Grok'],['custom','其他服务']].map(([id,name])=>`<option value="${id}" ${id===providerId?'selected':''}>${name}</option>`).join('')}</select></label>
  <label>图像模型 ID <span class="required">*</span><input id="setting-model" class="field" value="${esc(selected?.model_id||'')}" placeholder="填写账号可用的图像模型 ID"></label>
  <label>API Key ${selected?.configured?'（留空表示沿用）':'<span class="required">*</span>'}<input id="setting-key" class="field" type="password" autocomplete="new-password" placeholder="${selected?.configured?'留空则保留已存密钥':'首次配置必须填写'}"></label>
  <label id="setting-url-row" ${needsUrl?'':'hidden'}>接口地址 <span class="required">*</span><input id="setting-url" class="field" type="url" value="${esc(selected?.base_url||'')}" placeholder="https://…/images/generations"></label>
  <label id="setting-profile-row" ${providerId==='custom'?'':'hidden'}>其他服务协议 <span class="required">*</span><select id="setting-profile" class="field"><option value="openai_multipart" ${selected?.endpoint_profile==='openai_multipart'?'selected':''}>OpenAI 图片编辑 Multipart</option><option value="qwen_json" ${selected?.endpoint_profile==='qwen_json'?'selected':''}>JSON 多参考图</option></select></label>
  </div><div class="toolbar section-gap">${Object.entries(roles).map(([role,label])=>`<label class="inline-note"><input type="checkbox" class="setting-role" value="${role}" ${!selected||selected.roles.includes(role)?'checked':''}> ${label}</label>`).join('')}</div>
  <div class="toolbar section-gap"><button class="button primary" data-action="generation-save-config">保存配置</button>${selected?'<button class="button" data-action="generation-cancel-edit">取消编辑</button>':''}</div>
  <p class="inline-note">勾选此配置可用于哪些步骤。请确认模型支持参考图输入和图片输出。</p></section>
  <section class="panel section-gap"><h2>已保存配置</h2><div class="config-list">${state.providers.map(p=>`<div class="config-row"><strong>${esc(p.display_name)}</strong><span>${esc(p.service_id)} · ${esc(p.model_id)} · ${p.enabled?'已启用':'已停用'}${p.configured?'':' · 缺少密钥'}</span><small>${p.roles.map(role=>`${roles[role]}${p.defaults.includes(role)?'（默认）':''}`).join('、')}</small><div class="toolbar"><button class="button" data-action="generation-edit-config" data-id="${p.config_id}">编辑</button><button class="button" data-action="generation-toggle-config" data-id="${p.config_id}">${p.enabled?'停用':'启用'}</button>${p.roles.map(role=>`<button class="button" data-action="generation-default-config" data-id="${p.config_id}" data-role="${role}" ${!p.enabled||!p.configured?'disabled':''}>设为${roles[role]}默认</button>`).join('')}<button class="button danger" data-action="generation-delete-config" data-id="${p.config_id}">删除</button></div></div>`).join('')||'<p class="muted">尚未配置图像模型</p>'}</div></section>`;
}

export function generationRequestPreviewPanel(){const p=state.preview;if(!p)return '';
  return `<div class="panel section-gap" id="generation-request-preview"><h3>请求预览 · 尚未调用 AI</h3><p class="inline-note">${esc(p.provider_id)} · ${esc(p.model_id)} · ${p.operation==='refine'?'微调':'拼贴生成'}</p>
  ${p.warnings.map(w=>`<p class="inline-note">${esc(w)}</p>`).join('')}
  <div class="preview-images">${Object.entries(p.assets).map(([name,item])=>`<div><small>${{base:'基础图 / 上一版',guide:'位置引导图',source_board:'素材与风格参考板'}[name]||name}</small><img data-asset="${esc(item.url)}" alt="${esc(name)}"></div>`).join('')}</div>
  <details><summary>查看完整生成指令</summary><pre class="prompt-view">${esc(p.prompt_text)}</pre></details>
  <div class="toolbar section-gap"><button class="button primary" data-action="generation-submit">确认并调用图像 API</button><button class="button" data-action="generation-dismiss">返回修改</button></div></div>`;
}

export function generationPanel(task,garmentInstruction='',baseReady=Boolean(task?.base_asset_id)){
  if(!task)return '';
  if(state.displayMode==='result')return generationExportControls()+generationRefineControls()+
    (state.preview?.operation==='refine'?generationRequestPreviewPanel():'');
  const options=availableConfigs('generate');
  return `<div class="generation-controls"><h3>成衣要求与图像生成</h3><p class="inline-note">画布位置和大小会随局部要求提交；在此填写整件服装的生成要求。</p>
    <label class="generation-requirement">成衣要求（选填）<textarea class="field" id="generation-instruction" placeholder="请在此输入整件成衣的风格、结构或组合要求；留空则按画布生成">${esc(garmentInstruction)}</textarea></label>
    <p class="inline-note">本地预览不消耗图像调用；确认后按你配置的 API 发送一次请求。</p>
    <div class="toolbar">${options.length?`<select id="image-provider" class="field" aria-label="效果图生成配置">${options.map(p=>`<option value="${esc(p.config_id)}" ${p.config_id===state.provider?'selected':''}>${esc(p.display_name)} · ${esc(p.model_id)}</option>`).join('')}</select>`:'<span class="config-warning">尚未配置用于效果图生成的图像模型。</span>'}
    <button class="button" data-page="settings">设置接口</button>
    <button class="button primary" data-action="generation-preview" ${baseReady&&options.length?'':'disabled'}>${state.results.length?'基于当前拼贴重新生成':'检查拼贴画布并预览请求'}</button></div>
    ${state.job?`<p class="inline-note" id="generation-job-status">最近图像作业：${esc(state.job.status)}${state.job.error_code?' · '+esc(state.job.error_code):''}</p>`:''}
    ${state.preview?.operation==='generate'?generationRequestPreviewPanel():''}</div>`;
}

function generationExportControls(){
  if(!state.activeResult)return '';
  return `<div class="result-export-controls"><details class="export-menu"><summary class="button primary">导出当前版本 <span aria-hidden="true">▾</span></summary><div class="export-options"><button class="button" data-action="generation-download" data-format="png" data-id="${esc(state.activeResult)}">PNG</button><button class="button" data-action="generation-download" data-format="jpg" data-id="${esc(state.activeResult)}">JPG</button></div></details></div>`;
}

function refineJobStatus(job){
  const labels={queued:'请求已提交，等待处理',running:'正在调用图像 API 微调效果图',
    succeeded:'微调完成，新版本已保存',failed:'微调失败',outcome_unknown:'请求结果待确认'};
  return `${labels[job.status]||job.status}${job.error_code?' · '+job.error_code:''}`;
}

function generationRefineControls(){
  if(!state.refining)return '';
  const options=availableConfigs('refine');
  const job=state.job?.operation==='refine'&&!state.preview?state.job:null;
  return `<div class="form section-gap" id="generation-refine-controls"><h3>微调当前版本</h3><p class="inline-note">在左侧效果图框选 A、B、C… 处；选框可移动、缩放或删除。</p><label>整体微调要求（选填）<textarea class="field" id="refine-overall" placeholder="例如：只把正反面大身改成浅蓝色，其他细节及原有光影不变">${esc(state.overall)}</textarea></label>${state.regions.map((r,i)=>`<label>${String.fromCharCode(65+i)} 处修改要求<input class="field refine-instruction" data-index="${i}" value="${esc(r.instruction)}" placeholder="请指明框内具体部件及要改的细节"></label><button class="button danger" data-action="generation-delete-region" data-index="${i}">删除 ${String.fromCharCode(65+i)} 处</button>`).join('')}${options.length?`<label>微调配置<select id="refine-provider" class="field">${options.map(p=>`<option value="${esc(p.config_id)}" ${p.config_id===state.refineProvider?'selected':''}>${esc(p.display_name)} · ${esc(p.model_id)}</option>`).join('')}</select></label>`:'<p class="config-warning">尚未配置用于微调的图像模型。请到模型设置中勾选“效果图微调”。</p>'}<button class="button primary" data-action="generation-refine-preview" ${options.length?'':'disabled'}>预览微调请求</button>${job?`<div class="refine-job-status" role="status" aria-live="polite" data-status="${esc(job.status)}"><strong>微调进度</strong><span id="refine-job-status">${esc(refineJobStatus(job))}</span></div>`:''}</div>`;
}

export function generationResultPanel(){
  const current=state.results.find(v=>v.version_id===state.activeResult);
  if(!current)return '';
  const imageWidth=Number(current.width)>0?Number(current.width):2048;
  const imageHeight=Number(current.height)>0?Number(current.height):1024;
  return `<div class="generated-result" data-version-id="${esc(current.version_id)}"><div class="result-toolbar"><div class="result-version-row toolbar">${state.results.map(v=>`<button class="button ${v.version_id===state.activeResult?'primary':''}" data-action="generation-select-version" data-id="${esc(v.version_id)}">第 ${v.version_number} 版 · ${v.operation==='refine'?'微调':'拼贴生成'}</button>`).join('')}</div><div class="result-zoom-toolbar toolbar"><label class="inline-note" for="result-zoom">缩放 <output id="result-zoom-value">${Math.round(state.resultZoom*100)}%</output></label><input id="result-zoom" type="range" min="50" max="400" step="10" value="${Math.round(state.resultZoom*100)}"></div></div>
    <div class="result-viewport" id="result-viewport"><div class="result-stage" id="refine-stage" style="aspect-ratio:${imageWidth}/${imageHeight}"><img data-asset="/api/v1/result-versions/${esc(current.version_id)}/asset" alt="当前效果图" draggable="false" width="${imageWidth}" height="${imageHeight}"><div class="result-image-status" role="status">正在加载效果图…</div>${state.refining?state.regions.map((r,i)=>`<div class="refine-box" data-index="${i}" style="${styleRect(r.rect)}"><span>${String.fromCharCode(65+i)}</span><i class="refine-handle"></i></div>`).join(''):''}</div></div></div>`;
}

export function generationInput(event){
  if(event.target.id==='refine-overall')state.overall=event.target.value;
  if(event.target.classList.contains('refine-instruction'))state.regions[Number(event.target.dataset.index)].instruction=event.target.value;
  if(event.target.id==='image-provider'){state.provider=event.target.value;clearGenerationPreview();}
  if(event.target.id==='refine-provider'){state.refineProvider=event.target.value;clearGenerationPreview();}
  if(event.target.id==='setting-provider'){
    const id=event.target.value;
    document.getElementById('setting-url-row').hidden=!['qwen','custom'].includes(id);
    document.getElementById('setting-profile-row').hidden=id!=='custom';
  }
}

export async function generationAction(action,button,task,render,notify){
  if(action==='generation-edit-config'){state.editingConfig=button.dataset.id;return;}
  if(action==='generation-cancel-edit'){state.editingConfig=null;return;}
  if(action==='generation-save-config'){
    const old=state.providers.find(p=>p.config_id===state.editingConfig);
    const serviceId=document.getElementById('setting-provider').value;
    const body={display_name:document.getElementById('setting-name').value.trim(),
      service_id:serviceId,model_id:document.getElementById('setting-model').value.trim(),
      api_key:document.getElementById('setting-key').value.trim()||null,
      base_url:['qwen','custom'].includes(serviceId)?document.getElementById('setting-url').value.trim():null,
      endpoint_profile:serviceId==='custom'?document.getElementById('setting-profile').value:null,
      roles:[...document.querySelectorAll('.setting-role:checked')].map(x=>x.value),enabled:old?.enabled??true};
    if(!body.display_name||!body.model_id||!body.roles.length)throw new Error('请填写配置名称、模型 ID，并至少选择一项用途。');
    if(!old&&!body.api_key)throw new Error('首次配置请填写 API Key。');
    if(['qwen','custom'].includes(serviceId)&&!body.base_url)throw new Error('该服务商需要填写 HTTPS 接口地址。');
    await api(old?`/api/v1/ai-configs/${old.config_id}`:'/api/v1/ai-configs',old?'PUT':'POST',body,old?.revision??null);
    state.editingConfig=null;await loadGeneration(task?.task_id);notify('图像配置已保存；保存本身不调用图像 API。');return;
  }
  if(action==='generation-toggle-config'){
    const p=state.providers.find(x=>x.config_id===button.dataset.id);
    await api(`/api/v1/ai-configs/${p.config_id}/enabled`,'PATCH',{enabled:!p.enabled},p.revision);
    await loadGeneration(task?.task_id);notify(p.enabled?'配置已停用。':'配置已启用。');return;
  }
  if(action==='generation-default-config'){
    await api(`/api/v1/ai-defaults/${button.dataset.role}/${button.dataset.id}`,'PUT');
    if(button.dataset.role==='generate')state.provider=button.dataset.id;
    if(button.dataset.role==='refine')state.refineProvider=button.dataset.id;
    await loadGeneration(task?.task_id);notify('默认配置已更新。');return;
  }
  if(action==='generation-delete-config'){
    const p=state.providers.find(x=>x.config_id===button.dataset.id);
    if(!confirm(`删除“${p.display_name}”并清除本机保存的 API Key？历史效果图会保留。`))return;
    await api(`/api/v1/ai-configs/${p.config_id}`,'DELETE',null,p.revision);
    if(state.editingConfig===p.config_id)state.editingConfig=null;
    await loadGeneration(task?.task_id);notify('配置和密钥已删除。');return;
  }
  if(action==='generation-save-provider'){
    const id=document.getElementById('setting-provider').value;
    const model=document.getElementById('setting-model').value.trim();
    const key=document.getElementById('setting-key').value.trim();
    const url=document.getElementById('setting-url').value.trim();
    if(!model)throw new Error('请填写图像模型 ID。');
    if(!key&&!state.providers.find(p=>p.provider_id===id)?.configured)
      throw new Error('首次配置请填写 API Key。');
    if(['qwen','custom'].includes(id)&&!url)throw new Error('该服务商需要填写 HTTPS 接口地址。');
    if(['qwen','custom'].includes(id)&&!url.startsWith('https://'))
      throw new Error('接口地址必须以 https:// 开头。');
    state.provider=id;
    try{await api(`/api/v1/providers/${id}`,'PUT',{
      model_id:model,api_key:key||null,
      base_url:['qwen','custom'].includes(id)?url:null,
      endpoint_profile:id==='custom'?document.getElementById('setting-profile').value:null});}
    catch(error){const reasons={WINDOWS_CREDENTIAL_STORE_UNAVAILABLE:'本机无法保存加密凭据，请检查当前 Windows 用户对应用数据目录的写入权限。',
      INVALID_MODEL_ID:'模型 ID 格式无效，请检查是否含空格或特殊字符。',
      QWEN_WORKSPACE_URL_REQUIRED:'千问需填写账号所在地域的 Workspace 接口地址。',
      PROVIDER_URL_REQUIRED:'请填写有效的 HTTPS 接口地址。',API_KEY_REQUIRED:'首次配置请填写 API Key。',
      PROTOCOL_REQUIRED:'请为其他服务选择已支持的接口协议。'};
      throw new Error(reasons[error.message]||error.message);}
    await loadGeneration(task?.task_id);notify('图像接口已保存。');return;
  }
  if(!task)throw new Error('请先创建款式任务。');
  if(action==='generation-preview'||action==='generation-refine-preview'){
    const role=action==='generation-preview'?'generate':'refine';
    const id=role==='generate'?state.provider:state.refineProvider;
    const provider=availableConfigs(role).find(p=>p.config_id===id);
    if(!provider)throw new Error('请先在模型设置中保存图像接口。');
    if(action==='generation-preview')state.preview=await api(`/api/v1/style-tasks/${task.task_id}/generation-previews`,'POST',
      {provider_id:provider.provider_id,model_id:provider.model_id});
    else{
      if(!state.activeResult)throw new Error('请先选择要微调的版本。');
      state.preview=await api(`/api/v1/style-tasks/${task.task_id}/refine-previews`,'POST',{
        provider_id:provider.provider_id,model_id:provider.model_id,
        parent_version_id:state.activeResult,overall_instruction:state.overall,regions:state.regions});
    }
    state.requestKey=crypto.randomUUID();notify('预览已生成，尚未调用图像 API。');return;
  }
  if(action==='generation-submit'){
    if(!state.preview)throw new Error('请先生成请求预览。');
    const job=await api('/api/v1/generation-jobs','POST',{
      preview_id:state.preview.preview_id,input_hash:state.preview.input_hash},null,state.requestKey);
    state.job=job;state.preview=null;
    poll(job.job_id,task.task_id,render,notify);return;
  }
  if(action==='generation-dismiss'){clearGenerationPreview();return;}
  if(action==='generation-select-version'){
    state.activeResult=button.dataset.id;state.refining=true;state.regions=[];state.overall='';
    clearGenerationPreview();return;
  }
  if(action==='generation-tab'){
    state.displayMode=button.dataset.mode==='result'&&state.results.length?'result':'collage';
    if(state.displayMode==='result')state.refining=true;
    else clearGenerationPreview();
    return;
  }
  if(action==='generation-download'){
    const format=button.dataset.format==='jpg'?'jpg':'png';
    await download(`/api/v1/result-versions/${button.dataset.id}/download?format=${format}`,
      `montage-${button.dataset.id}.${format}`);return;
  }
  if(action==='generation-start-refine'){
    state.activeResult=button.dataset.id;state.refining=true;state.regions=[];state.overall='';
    state.displayMode='result';
    clearGenerationPreview();return;
  }
  if(action==='generation-regenerate'){
    state.refining=false;state.displayMode='collage';clearGenerationPreview();
    notify('可继续添加或调整素材；确认拼贴后生成新版本，旧版会保留。');return;
  }
  if(action==='generation-delete-region'){
    state.regions.splice(Number(button.dataset.index),1);clearGenerationPreview();return;
  }
}

async function poll(jobId,taskId,render,notify){
  for(let i=0;i<300;i++){
    await new Promise(resolve=>setTimeout(resolve,1000));
    try{
      const job=await api(`/api/v1/generation-jobs/${jobId}`);
      if(state.taskId!==taskId)return;
      state.job=job;
      if(!['queued','running'].includes(state.job.status)){
        await loadGeneration(taskId);
        if(state.job.status==='succeeded'){state.displayMode='result';state.refining=true;
          state.activeResult=state.results[0]?.version_id||null;
          state.regions=[];state.overall='';}
        await render();
        notify(state.job.status==='succeeded'?'效果图已保存为新版本。':
          state.job.status==='outcome_unknown'?'请求结果不确定；请先检查供应商记录，再决定是否重新生成。':
          `生成失败：${state.job.error_code||state.job.status}`);return;
      }
      const status=document.getElementById('generation-job-status');
      if(status&&state.taskId===taskId)status.textContent=`最近图像作业：${state.job.status}`;
      const refineStatus=document.getElementById('refine-job-status');
      if(refineStatus&&state.taskId===taskId&&state.job.operation==='refine'){
        refineStatus.textContent=refineJobStatus(state.job);
        refineStatus.parentElement.dataset.status=state.job.status;
      }
    }catch(error){
      const refineStatus=document.getElementById('refine-job-status');
      if(refineStatus&&state.taskId===taskId&&state.job?.operation==='refine'){
        refineStatus.textContent=`状态查询失败：${error.message}。请刷新页面核对结果。`;
        refineStatus.parentElement.dataset.status='outcome_unknown';
      }
      notify(error.message);return;
    }
  }
  const refineStatus=document.getElementById('refine-job-status');
  if(refineStatus&&state.taskId===taskId&&state.job?.operation==='refine'){
    refineStatus.textContent='状态查询已暂停，请刷新页面核对结果。';
    refineStatus.parentElement.dataset.status='outcome_unknown';
  }
}

export function bindRefineCanvas(render){
  if(!state.refining)return;
  const stage=document.getElementById('refine-stage');if(!stage)return;
  const image=stage.querySelector('img');
  let drag=null;
  stage.onpointerdown=event=>{
    if(event.button!==0||!image?.complete||!image.naturalWidth)return;
    const target=event.target.closest('.refine-box');
    const index=target?Number(target.dataset.index):-1;
    const mode=event.target.classList.contains('refine-handle')?'resize':target?'move':'draw';
    const bounds=image.getBoundingClientRect();
    drag={pointer:event.pointerId,mode,index,start:{x:event.clientX,y:event.clientY},
      rect:index>=0?{...state.regions[index].rect}:null,bounds};
    stage.setPointerCapture(event.pointerId);event.preventDefault();
  };
  stage.onpointermove=event=>{
    if(!drag||event.pointerId!==drag.pointer)return;
    const dx=(event.clientX-drag.start.x)/drag.bounds.width;
    const dy=(event.clientY-drag.start.y)/drag.bounds.height;
    let rect;
    if(drag.mode==='draw')rect=rectFromPointer(drag.start,{x:event.clientX,y:event.clientY},drag.bounds);
    else if(drag.mode==='resize')rect={...drag.rect,w:clamp(drag.rect.w+dx,.01,1-drag.rect.x),
      h:clamp(drag.rect.h+dy,.01,1-drag.rect.y)};
    else rect={...drag.rect,x:clamp(drag.rect.x+dx,0,1-drag.rect.w),
      y:clamp(drag.rect.y+dy,0,1-drag.rect.h)};
    if(drag.mode==='draw'){
      let draft=stage.querySelector('.refine-draft');
      if(!draft){draft=document.createElement('div');draft.className='refine-box refine-draft';stage.append(draft);}
      draft.style.cssText=styleRect(rect);
    }else{
      state.regions[drag.index].rect=rect;
      stage.querySelector(`[data-index="${drag.index}"]`).style.cssText=styleRect(rect);
    }
    drag.current=rect;
  };
  stage.onpointerup=event=>{
    if(!drag||event.pointerId!==drag.pointer)return;
    if(drag.mode==='draw'){
      const draft=stage.querySelector('.refine-draft');
      if(drag.current?.w>=.01&&drag.current?.h>=.01&&state.regions.length<26){
        const index=state.regions.length;state.regions.push({rect:drag.current,instruction:''});
        if(draft){draft.classList.remove('refine-draft');draft.dataset.index=String(index);
          draft.innerHTML=`<span>${String.fromCharCode(65+index)}</span><i class="refine-handle"></i>`;}
      }else draft?.remove();
    }
    const pointer=drag.pointer;drag=null;
    if(stage.hasPointerCapture(pointer))stage.releasePointerCapture(pointer);
    clearGenerationPreview();document.getElementById('generation-request-preview')?.remove();
    const controls=document.getElementById('generation-refine-controls');
    if(controls)controls.outerHTML=generationRefineControls();
  };
  stage.onpointercancel=event=>{
    if(!drag||event.pointerId!==drag.pointer)return;
    stage.querySelector('.refine-draft')?.remove();
    if(drag.index>=0){state.regions[drag.index].rect=drag.rect;
      const box=stage.querySelector(`[data-index="${drag.index}"]`);
      if(box)box.style.cssText=styleRect(drag.rect);}
    drag=null;
  };
}
