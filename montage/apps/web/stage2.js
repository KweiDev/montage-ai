import {api,asset,clearAssets,download,previewRegion,startSession} from './stage2_api.js';
import {homePage} from './home.js';
import {centeredPlacementRect,clamp,constrainSymmetricRect,fitImageSize,guideContentBox,guideToImageRect,imageToGuideRect,mirrorRect,movePlacementRect,previewCanvasSize,rectFromPointer,resizePlacementRect,styleRect} from './stage2_geometry.js';
import {availableConfigs,defaultConfig,bindRefineCanvas,clearGenerationPreview,generationAction,generationActiveResultId,generationDisplayMode,generationInput,generationPanel,
  generationRequestPreviewPanel,generationResultPanel,generationResultZoom,setGenerationResultZoom,loadGeneration,settingsPage} from './stage4_generation.js';

const content=document.getElementById('content'), statusNode=document.getElementById('status');
const upload=document.getElementById('upload');
const state={page:'home',home:null,images:[],bases:[],details:[],tasks:[],task:null,image:null,regions:[],
  draft:null,verifiedRect:null,verifiedPreviewUrl:null,previewEpoch:0,editingRegionId:null,selectedRegion:null,activePlacement:null,pendingBase:null,view:'front',fabricScope:'region',symmetricMode:false,otherViewMode:false,preparation:null,zoom:1,
  garmentInstructionDraft:'',preparationConfirm:false,preparationSubmitting:false,backupValidation:null,
  preparationConfigId:null,preparationError:'',returnAfterConfig:false,canvasView:'both',canvasZoom:1,inboxFilter:'all'};
const categories={garment:'成衣',collar:'领口',cuff:'袖口',hem:'下摆',pattern:'图案',fabric:'面料',trim:'辅料',pocket:'口袋',other:'其他'};
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const option=(value,label,current)=>`<option value="${value}" ${value===current?'selected':''}>${label}</option>`;
const instanceLabel=p=>`${p.target_view==='front'?'正面':'背面'}${p.rect.x+p.rect.w/2<.42?'左侧':p.rect.x+p.rect.w/2>.58?'右侧':'中部'}`;
const message=text=>{statusNode.textContent=text;};
let assetLoadError=false,annotationResizeObserver=null;
let resultRefreshEpoch=0;
function clearVerified(){state.previewEpoch++;if(state.verifiedPreviewUrl)URL.revokeObjectURL(state.verifiedPreviewUrl);
  state.verifiedPreviewUrl=null;state.verifiedRect=null;}

async function refreshLists(){
  const [images,bases,details,tasks]=await Promise.all([api('/api/v1/inbox/images'),api('/api/v1/library/bases'),
    api('/api/v1/library/details'),api('/api/v1/style-tasks')]);
  Object.assign(state,{images,bases,details,tasks});
}
async function refreshTask(){if(state.task){state.task=await api(`/api/v1/style-tasks/${state.task.task_id}`);await loadPreparation();}clearGenerationPreview();}
async function openTwoViewTask(id){
  let task=await api(`/api/v1/style-tasks/${id}`);
  if(task.view_mode==='front'){
    task=await api(`/api/v1/style-tasks/${id}`,'PATCH',{
      name:task.name,category:task.category,gender:task.gender,age_band:task.age_band,
      launch_season:task.launch_season,view_mode:'front_back',
      base_asset_id:task.base_asset_id,back_base_asset_id:task.back_base_asset_id||null,
      garment_instruction:task.garment_instruction||''},task.revision);
  }
  return task;
}
async function loadPreparation(){state.preparation=state.task?await api(`/api/v1/style-tasks/${state.task.task_id}/base-preparation`):null;}
function baseNeedsPreparation(){if(!state.task?.base_asset_id)return false;
  return [state.task.base_asset_id,state.task.back_base_asset_id].some(id=>state.bases.find(b=>b.base_asset_id===id)?.kind==='garment');}
function baseIsReady(){return Boolean(state.task?.base_asset_id&&(!baseNeedsPreparation()||state.preparation?.accepted));}
async function run(action,successMessage='本地数据已保存。'){
  try{await action();await render();if(successMessage&&!assetLoadError)message(successMessage);return true;}
  catch(error){message(error.message);return false;}
}
async function openAnnotation(id){clearVerified();state.image=state.images.find(x=>x.image_id===id);
  if(!state.image)throw new Error('图片已不在收件箱。');
  state.regions=await api(`/api/v1/images/${id}/regions`);
  state.draft=null;state.editingRegionId=null;state.page='annotation';}

function inboxGroup(item){return state.images.filter(image=>item.product_id?
  image.product_id===item.product_id:image.image_id===item.image_id)
  .sort((a,b)=>(a.image_role==='main'?0:1)-(b.image_role==='main'?0:1)||a.image_index-b.image_index);}
function inbox(){
  const products=new Map(),uploads=[];
  for(const item of state.images){
    if(!item.product_id){uploads.push(item);continue;}
    if(!products.has(item.product_id))products.set(item.product_id,[]);
    products.get(item.product_id).push(item);
  }
  const visible=[...products.values(),...uploads.map(item=>[item])].filter(images=>{
    const archived=images.every(item=>item.archived);
    return state.inboxFilter==='archived'?archived:!archived;});
  const productCards=visible.map(images=>{
    images.sort((a,b)=>(a.image_role==='main'?0:1)-(b.image_role==='main'?0:1)||a.image_index-b.image_index);
    const first=images[0];
    const next=images.find(item=>!item.reviewed&&!item.archived)||first;
    const summary=`${first.store_name||'本地上传'} · ${state.inboxFilter==='archived'?'已归档':images.filter(item=>!item.reviewed&&!item.archived).length+' 张待处理'}${first.warning_code?' · 部分图片未取得':''}`;
    return `<article class="card inbox-product"><div class="inbox-cover"><img data-asset="${esc(first.asset_url)}" alt="商品封面"><span class="inbox-count">${images.length} 张</span></div>
      <strong title="${esc(first.product_title||'未命名商品')}">${esc(first.product_title||'未命名商品')}</strong>
      <small title="${esc(summary)}">${esc(summary)}</small>
      <div class="toolbar"><button class="button" data-action="download-cover" data-id="${first.image_id}">下载首张图</button>
      <button class="button primary" data-action="view" data-id="${next.image_id}">查看并标注</button></div></article>`;
  });
  return `<div class="hero"><div><h1>灵感收件箱</h1><p>每件商品集中展示，进入后逐张查看与标注。</p></div><div class="toolbar"><button class="button primary" data-action="upload">上传本地图片</button></div></div>
    <p class="inline-note">上传的图片在这里标注；已有的多图商品仍集中显示。处理过的图片可在“已归档”查看。</p>
    <div class="toolbar inbox-filters">${[['all','上传待处理'],['archived','已归档']].map(([key,label])=>`<button class="button ${state.inboxFilter===key?'primary':''}" data-action="inbox-filter" data-filter="${key}">${label}</button>`).join('')}${state.inboxFilter==='all'?`<button class="button danger inbox-bulk-action" data-action="inbox-archive-all" ${productCards.length?'':'disabled'}>一键归档</button>`:state.inboxFilter==='archived'?`<button class="button danger inbox-bulk-action" data-action="inbox-delete-all" ${productCards.length?'':'disabled'}>一键删除</button>`:''}</div>
    <div class="grid inbox-grid">${productCards.join('')||'<div class="empty-state">这里还没有图片。上传本地图片后会显示在这里。</div>'}</div>`;
}

function annotation(){
  const item=state.image;if(!item)return inbox();
  const group=inboxGroup(item),index=group.findIndex(image=>image.image_id===item.image_id);
  const editing=state.regions.find(r=>r.region_id===state.editingRegionId);
  return `<div class="hero"><div><h1>图片标注</h1><p>${esc(item.product_title||'本地上传')} · 第 ${index+1} 张 / 共 ${group.length} 张</p></div><div class="toolbar"><button class="button" data-action="download-image">下载原图</button><button class="button" data-action="back-inbox">返回收件箱</button></div></div>
    <div class="toolbar annotation-nav"><button class="button" data-action="annotation-prev" ${index>0?'':'disabled'}>上一张</button><span>第 ${index+1} 张 / 共 ${group.length} 张</span><button class="button" data-action="annotation-next" ${index<group.length-1?'':'disabled'}>下一张</button></div>
    <div class="annotation-strip">${group.map((image,i)=>`<button class="annotation-thumb ${image.image_id===item.image_id?'selected':''}" data-action="annotation-image" data-id="${image.image_id}"><img data-asset="${esc(image.asset_url)}" alt="第 ${i+1} 张"><small>${i+1}${image.reviewed?' ✓':''}</small></button>`).join('')}</div>
    <div class="split"><section class="panel"><div class="toolbar" style="margin-bottom:10px"><label class="inline-note" for="image-zoom">查看比例 ${Math.round(state.zoom*100)}%</label><input id="image-zoom" type="range" min="50" max="200" step="10" value="${Math.round(state.zoom*100)}"><button class="button" data-action="reset-selection" ${state.draft?'':'disabled'}>重新框选</button></div><div class="image-stage"><div class="image-wrap"><img class="annotation-image" data-asset="${esc(item.asset_url)}" alt="待标记原图" draggable="false"><div class="annotation-layer">${state.regions.map((r,i)=>`<div class="saved-box" style="${styleRect(r.rect)}"><span>${i+1}</span></div>`).join('')}${['top','left','right','bottom'].map(side=>`<div class="selection-shade shade-${side}" hidden></div>`).join('')}<div id="draft-box" class="draw-box" hidden><span class="selection-label">当前框选 <span id="selection-size"></span></span>${['nw','n','ne','e','se','s','sw','w'].map(dir=>`<span class="resize-handle ${dir}" data-dir="${dir}" title="拖动缩放"></span>`).join('')}</div></div></div></div><p class="inline-note">拖动绘制选区；八个控制点可调整边缘。要修改已保存区域，请点击右侧“调整”。</p></section>
    <aside class="panel"><h2>${editing?'调整已保存区域':'保存区域到素材库'}</h2><div id="selection-preview" class="selection-preview" hidden><h3>当前选区 · 保存前核对</h3><canvas id="selection-crop" aria-label="拖动中的选区预览"></canvas><img id="verified-crop" alt="已核对的完整裁图" hidden><p id="crop-status" class="inline-note">正在绘制选区…</p></div><div class="form"><label>类别<select id="region-category" class="field">${Object.entries(categories).map(([k,v])=>option(k,v,editing?.category||'other')).join('')}</select></label><label>名称或标签<input id="region-label" class="field" maxlength="120" value="${esc(editing?.label||'')}" placeholder="例如：蓝色条纹袖口"></label><label class="permanent-option"><input id="region-permanent" type="checkbox" ${editing?.is_permanent?'checked':''}><span>永久标记<small>一键删除素材时保留此素材</small></span></label><div class="toolbar"><button class="button primary" data-action="save-region" disabled>${editing?'保存调整':'确认裁图并保存区域'}</button>${editing?'<button class="button" data-action="cancel-region-edit">取消调整</button>':''}</div></div><div class="section-gap"><h3>这张图已标记的区域</h3><div class="annotated-list">${state.regions.map((r,i)=>`<div class="saved-region"><img data-asset="/api/v1/regions/${r.region_id}/preview" alt="${esc(r.label||categories[r.category])}的实际裁图"><span>${i+1}. ${esc(categories[r.category])} · ${esc(r.label||'未命名')}${r.is_permanent?' · 永久保留':''}</span><button class="button" data-action="edit-region" data-id="${r.region_id}">调整</button><button class="button danger" data-action="delete-region" data-id="${r.region_id}" data-revision="${r.revision}">删除</button></div>`).join('')||'<p class="muted">尚未保存区域</p>'}</div></div><div class="annotation-actions"><button class="button primary" data-action="annotation-complete">完成本张，查看下一张</button><button class="button" data-action="annotation-archive">其余图片暂不标注，归档本商品</button><button class="button danger" data-action="annotation-delete-image">删除本张图片</button></div></aside></div>`;
}

function baseShelf(view='front'){const selected=view==='back'?state.task?.back_base_asset_id:state.task?.base_asset_id;
  const bases=state.bases.filter(base=>view==='back'?base.kind==='garment':
    state.page!=='workbench'||base.kind==='garment'||base.category===state.task?.category);
  return `<div class="shelf">${bases.map(base=>`<button class="card ${base.back_asset_url?'pair-card':''} ${selected===base.base_asset_id?'selected':''}" data-action="select-base" data-view="${view}" data-id="${base.base_asset_id}">${base.back_asset_url?`<span class="base-pair"><span><img data-asset="${esc(base.asset_url)}" alt="${esc(base.label)}正面"><small>正面</small></span><span><img data-asset="${esc(base.back_asset_url)}" alt="${esc(base.label)}背面"><small>背面</small></span></span>`:`<img data-asset="${esc(base.asset_url)}" alt="${esc(base.label)}">`}<strong>${esc(base.label)}</strong><small>${base.kind==='garment'?(base.is_permanent?'永久保留 · 成衣':'已标记成衣 · 单张照片'):'正反面素版'}</small></button>`).join('')||'<p class="muted">此品类没有素版；可以选择成衣照片。</p>'}</div>`;}
function detailGrid(){return `<div class="detail-selector">${state.details.map(item=>`<button class="card ${state.selectedRegion===item.region_id?'selected':''}" data-action="select-detail" data-id="${item.region_id}"><img data-asset="/api/v1/regions/${item.region_id}/preview" alt="${esc(item.label)}"><strong>${esc(item.label||categories[item.category])}</strong><small>${esc(categories[item.category])}${item.is_permanent?' · 永久保留':''}</small></button>`).join('')||'<div class="empty-state">尚无局部素材</div>'}</div>`;}
function library(){return `<div class="hero"><div><h1>素材库</h1><p>从成衣或素版中选一种作为基础服装，再选择局部素材。素版卡片同时展示正面与背面；新增素材排在前面。</p></div><div class="toolbar"><button class="button danger" data-action="library-clear">一键删除素材</button><button class="button" data-page="inbox">去标记图片</button></div></div><section class="panel"><h2>基础服装 · 成衣或素版</h2>${baseShelf()}</section><section class="panel section-gap"><h2>局部素材</h2>${detailGrid()}</section>`;}

function backupPage(){const result=state.backupValidation;
  const counts=result?.manifest?.db_counts||{};
  return `<div class="hero"><div><h1>备份与恢复</h1><p>将本机数据保存为备份文件，或先校验备份再恢复。</p></div></div>
    <section class="panel"><h2>导出备份</h2><p class="inline-note">包含图片、标注、款式与效果图，以及旧版本保存的来源记录；不包含浏览器资料和模型密钥。请把文件保存在可信位置。</p><button class="button primary" data-action="backup-export">导出备份文件</button></section>
    <section class="panel section-gap"><h2>验证与恢复</h2><p class="inline-note">先选择 .montage-backup 文件。校验不会改变当前数据。</p><input id="backup-file" class="field" type="file" accept=".montage-backup,.zip"><button class="button" data-action="backup-validate">校验备份</button>
    ${result?`<div class="section-gap"><strong>校验通过</strong><p>历史来源 ${counts.collection_source||0} · 商品 ${counts.source_product||0} · 图片 ${counts.source_image||0} · 标注 ${counts.region_asset||0} · 款式 ${counts.design_task||0} · 效果图 ${counts.design_version||0}</p><p class="inline-note">来源版本 ${esc(result.manifest.app_version)}，数据库版本 ${esc(result.manifest.schema_version)}。恢复后需要重启应用、重新填写模型密钥。</p><div class="toolbar"><button class="button primary" data-action="backup-restore" data-mode="new">恢复到新数据目录</button><button class="button danger" data-action="backup-restore" data-mode="replace">替换当前使用的数据</button></div></div>`:''}</section>`;}

function taskForm(){const t=state.task||{name:'',category:'coat',gender:'unisex',age_band:'small',launch_season:'spring_autumn'};
  return `<div class="task-form-row"><label>款式名称<input class="field" id="task-name" maxlength="120" value="${esc(t.name)}" placeholder="由设计师命名"></label><label>品类<select class="field" id="task-category">${[['vest','背心'],['short_sleeve_tee','短袖T恤'],['long_sleeve_tee','长袖T恤'],['sweatshirt','卫衣'],['sweater','毛衣'],['coat','外套'],['shirt','衬衫'],['skirt','半身裙'],['pants','裤子'],['dress','连衣裙'],['other','其他']].map(([k,v])=>option(k,v,t.category)).join('')}</select></label><label>性别<select class="field" id="task-gender">${[['girl','女童'],['boy','男童'],['unisex','中性']].map(([k,v])=>option(k,v,t.gender)).join('')}</select></label><label>适龄段<select class="field" id="task-age">${[['small','小童'],['medium','中童'],['large','大童']].map(([k,v])=>option(k,v,t.age_band)).join('')}</select></label><label>上市季节<select class="field" id="task-season">${[['spring_autumn','春/秋'],['summer','夏'],['winter','冬']].map(([k,v])=>option(k,v,t.launch_season)).join('')}</select></label></div><div class="toolbar task-save-row"><button class="button primary" data-action="save-task">${state.task?'保存基本信息':'创建款式任务'}</button></div>`;}
function canvas(view){const task=state.task;
  const baseId=view==='back'?(task?.back_base_asset_id||task?.base_asset_id):task?.base_asset_id;
  const base=state.bases.find(x=>x.base_asset_id===baseId);
  const baseUrl=state.preparation?.accepted&&baseNeedsPreparation()?`/api/v1/style-tasks/${task.task_id}/prepared-views/${view}`:
    view==='back'&&(base?.kind==='template'||(baseId&&!base&& !task?.back_base_asset_id))?`/api/v1/library/bases/${baseId}/back-asset`:
    view==='back'&&!task?.back_base_asset_id?'':base?.asset_url||(baseId?`/api/v1/library/bases/${baseId}/asset`:null);
  const places=(task?.placements||[]).filter(p=>p.target_view===view);
  return `<div><p class="canvas-title">${view==='front'?'正面':'背面'} · ${places.length} 处素材 · 可移动、缩放、旋转</p><div class="canvas" data-view="${view}">${baseUrl?`<img data-asset="${esc(baseUrl)}" alt="${esc(base?.label||'底稿')}">`:`<span class="empty">${view==='back'?'添加反面成衣，或先转化正面成衣以推断背面':'先选择基础服装'}</span>`}${places.filter(p=>!(p.mode==='fabric'&&p.scope==='whole')).map(p=>`<div class="placed ${state.activePlacement===p.placement_id?'active':''}" data-placement="${p.placement_id}" style="${styleRect(p.rect)};transform:rotate(${p.rotation_deg||0}deg)"><img data-asset="/api/v1/regions/${p.region_id}/preview" alt="局部素材"><span class="placed-label">${esc(state.details.find(d=>d.region_id===p.region_id)?.label||'局部素材')} · #${p.display_no||'?'} · ${instanceLabel(p)}</span><span class="rotate-handle" title="拖动旋转">↻</span><span class="handle" title="拖动缩放"></span></div>`).join('')}${places.filter(p=>p.mode==='fabric'&&p.scope==='whole').map(p=>`<span class="fabric-chip">整件面料：${esc(state.details.find(d=>d.region_id===p.region_id)?.label||'已选择')}</span>`).join('')}</div></div>`;
}
function placementControls(){if(!state.task)return '';
  const places=state.task.placements||[],selected=places.find(p=>p.placement_id===state.activePlacement);
  const group=selected?places.filter(p=>p.feature_group_id===selected.feature_group_id):[];
  const name=p=>state.details.find(d=>d.region_id===p.region_id)?.label||'素材';
  return `<div class="section-gap" id="placement-controls"><h3>当前放置的素材</h3>${places.map(p=>`<div class="placement-row"><button class="button" data-action="focus-placement" data-id="${p.placement_id}">#${p.display_no||'?'}</button><span>${esc(name(p))} · ${instanceLabel(p)}${p.scope==='whole'?' · 整件面料':''}${p.symmetry_pair_id?' · 同面镜像':''}</span>${p.symmetry_pair_id?'':`<button class="button" data-action="duplicate-placement" data-id="${p.placement_id}">复制</button>`}<button class="button danger" data-action="delete-placement" data-id="${p.placement_id}">删除此处</button></div>`).join('')||'<p class="muted">尚未放置局部素材</p>'}${selected?`<div class="form section-gap"><label>${esc(name(selected))} · 此款式 #${selected.display_no||'?'} · ${instanceLabel(selected)} 局部要求（选填）<textarea class="field" id="placement-instruction" placeholder="请在此处添加对素材的修改要求，比如颜色、花纹和图案等">${esc(selected.instruction)}</textarea></label><p class="inline-note">${group.length>1?`此要求同步到关联的 ${group.length} 处；删除其中一处后，其余位置仍保留此要求。`:'此要求只作用于这一处素材。'}</p><label>旋转角度（顺时针，°）<input class="field" id="placement-rotation" type="number" min="-180" max="180" step="1" value="${selected.rotation_deg||0}"></label>${selected.mode==='fabric'?`<label>面料应用范围<select class="field" id="placement-scope">${option('region','局部',selected.scope)}${option('whole','整件',selected.scope)}</select></label>`:''}<div class="toolbar"><button class="button" data-action="save-placement">保存这处要求</button>${selected.symmetry_pair_id?'<button class="button" data-action="unlink-placement">解除同面镜像</button>':''}</div></div>`:''}</div>`;
}
function selectedDetailActions(detail){if(!detail)return '<p class="muted">先选择一张局部素材。</p>';
  return `<div class="toolbar section-gap"><strong>已选：${esc(detail.label||categories[detail.category])}</strong><button class="button primary" data-action="place-detail" data-view="front" ${baseIsReady()?'':'disabled'}>加入正面预览</button>${state.task?.view_mode==='front_back'?`<button class="button" data-action="place-detail" data-view="back" ${baseIsReady()?'':'disabled'}>加入背面预览</button>`:''}</div>${state.task?.view_mode==='front_back'?`<label class="inline-note"><input type="checkbox" id="other-view-mode" ${state.otherViewMode?'checked':''}> 这一素材在正反面均可见（关联放置，背面按穿着者左右位置映射）</label>`:''}`;
}
function preparationErrorMessage(code){
  const [base,providerCode]=String(code||'').split(':',2);
  if(base==='PROVIDER_REJECTED_429'){
    const reasons={
      SetLimitExceeded:'模型或接入点的用量上限已触发，请检查服务商控制台的用量设置。',
      ModelAccountRpmRateLimitExceeded:'当前模型的每分钟请求数上限已触发。',
      ModelAccountTpmRateLimitExceeded:'当前模型的每分钟 Token 上限已触发。',
      ModelAccountIpmRateLimitExceeded:'当前模型的每分钟图片数上限已触发。',
      ModelAccountConcurrentRequestsLimitExceeded:'当前模型的并发请求上限已触发。',
      APIAccountRpmRateLimitExceeded:'当前图片接口的每分钟请求数上限已触发。',
      AccountRateLimitExceeded:'账户级请求频率上限已触发。',
      AccountQuotaExceeded:'服务商报告账户配额不足，请查看账户与模型服务状态。',
      QuotaExceeded:'服务商报告配额限制，请查看模型试用额度及具体配额。',
      RequestBurstTooFast:'短时间请求过密，触发服务商的突发保护。',
      ServerOverloaded:'服务商当前负载较高。'
    };
    return providerCode?`服务商返回 429（${providerCode}）：${reasons[providerCode]||'请根据此错误码检查服务商控制台。'}`:
      '服务商返回 429。此记录未保存具体错误码，无法判断是用量上限、频率限制还是临时保护。';
  }
  const errors={API_KEY_REQUIRED:'所选配置缺少 API Key，请到模型设置中补充。',
    CONFIG_NOT_AVAILABLE:'所选配置已停用、删除，或未勾选成衣转化用途。',
    PROVIDER_REJECTED_401:'服务商拒绝了 API Key，请检查配置。',
    PREPARATION_FAILED:'转化未完成，请检查模型是否支持参考图输入与图片输出。',
    PROCESS_INTERRUPTED:'应用关闭导致转化中断，可以重新调用。'};
  return errors[base]||String(code||'');
}
function preparationPanel(){if(!baseNeedsPreparation())return '';
  const p=state.preparation||{status:'idle'};
  const options=availableConfigs('prepare');
  const selected=options.find(c=>c.config_id===state.preparationConfigId)||defaultConfig('prepare');
  const result=p.has_result&&!p.stale?`<div class="preparation-result"><img data-asset="/api/v1/base-preparations/${p.preparation_id}/result" alt="成衣转化平面底稿"><div class="toolbar"><button class="button primary" data-action="accept-preparation" data-id="${p.preparation_id}">确认这张平面底稿</button><button class="button" data-action="start-preparation">重新转化</button></div></div>`:'';
  const action=p.status==='queued'||p.status==='running'?'<button class="button" data-action="refresh-preparation">刷新状态</button>':
    p.has_result&&!p.latest_accepted&&!p.stale?'':p.accepted?
    `<button class="button" data-action="start-preparation" ${options.length?'':'disabled'}>重新转化成衣</button>`:
    `<button class="button primary" data-action="start-preparation" ${options.length?'':'disabled'}>调用 AI 转化成衣</button>`;
  return `<div class="preparation-panel section-gap"><div class="preparation-heading"><h3>成衣转化为平面底稿</h3><span class="badge">${esc(({idle:'尚未转化',queued:'排队中',running:'处理中',succeeded:'转化完成',failed:'转化失败'})[p.status]||p.status)}${p.accepted?' · 已确认':''}</span></div>
    ${p.error_code||state.preparationError?`<p class="config-warning" role="alert">${esc(preparationErrorMessage(p.error_code||state.preparationError))}</p>`:''}
    <div class="preparation-action-row">${options.length?`<label class="inline-note">成衣转化配置<select id="preparation-provider" class="field">${options.map(c=>`<option value="${c.config_id}" ${c.config_id===selected?.config_id?'selected':''}>${esc(c.display_name)} · ${esc(c.model_id)}</option>`).join('')}</select></label>`:`<div class="config-warning" role="alert">尚无成衣转化配置。<button class="button" data-page="settings">前往模型设置</button></div>`}<div class="preparation-primary-action">${action}</div></div>
    ${state.preparationConfirm&&selected?`<div class="preparation-confirm"><strong>确认调用 ${esc(selected.display_name)}？</strong><p class="inline-note">将发送所选成衣照片，生成同一件衣服的正反面平面底稿；此操作会消耗你自己的 API 额度。</p><button class="button primary" data-action="confirm-preparation">确认并调用图像 API</button><button class="button" data-action="cancel-preparation">返回</button></div>`:''}
    ${p.has_result&&!p.latest_accepted&&!p.stale?result:''}</div>`;
}
function backBaseSelector(){
  const front=state.bases.find(base=>base.base_asset_id===state.task?.base_asset_id);
  if(!front)return '';
  if(front.kind==='template')return '<p class="inline-note">所选素版已包含正反面图片，画布下方会同时显示两面。</p>';
  return `<h3>反面成衣照片（选填）</h3><p class="inline-note">正反面照片分别选入；只提供正面时，AI 转化时推断背面。</p><button class="button" data-action="clear-back-base" ${state.task.back_base_asset_id?'':'disabled'}>使用自动背面</button>${baseShelf('back')}`;
}
function workbenchPreview(){
  const hasResult=Boolean(state.task&&generationDisplayMode()==='result');
  const tabs=`<div class="result-view-tabs toolbar"><button class="button ${hasResult?'':'primary'}" data-action="generation-tab" data-mode="collage" aria-pressed="${!hasResult}">拼贴画布</button><button class="button ${hasResult?'primary':''}" data-action="generation-tab" data-mode="result" aria-pressed="${hasResult}">效果图</button></div>`;
  const collage=`<div data-workbench-view="collage" ${hasResult?'hidden':''}><div class="canvas-toolbar toolbar"><span class="inline-note">查看画布</span>${[['both','正反面'],['front','正面'],['back','背面']].map(([view,label])=>`<button class="button ${state.canvasView===view?'primary':''}" data-action="canvas-view" data-view="${view}" aria-pressed="${state.canvasView===view}">${label}</button>`).join('')}<label class="inline-note" for="canvas-zoom">缩放 <output id="canvas-zoom-value">${Math.round(state.canvasZoom*100)}%</output></label><input id="canvas-zoom" type="range" min="50" max="400" step="10" value="${Math.round(state.canvasZoom*100)}"></div><div class="canvas-viewport"><div class="canvas-grid ${state.canvasView==='both'?'':'focused'}" style="--canvas-width:${state.canvasZoom*100}%">${state.task?(state.task.view_mode==='front_back'?['front','back']:['front']).map(view=>`<div data-canvas-panel="${view}" ${state.canvasView!=='both'&&state.canvasView!==view?'hidden':''}>${canvas(view)}</div>`).join(''):'<div class="empty-state"></div>'}</div></div><p class="preview-flag">拖动局部素材调整位置，右下角缩放，左下角旋转。</p></div>`;
  const result=`<div data-workbench-view="result" ${hasResult?'':'hidden'}>${generationResultPanel()||'<p class="empty-state">生成后可在这里查看和微调效果图。</p>'}</div>`;
  const controls=generationPanel(state.task,state.garmentInstructionDraft,baseIsReady());
  return `<div class="preview-workspace ${controls?'':'preview-workspace-full'}"><div class="preview-stage">${tabs}${collage}${result}</div>${controls?`<aside class="preview-controls">${controls}</aside>`:''}</div>`;
}
function workbench(){const detail=state.details.find(x=>x.region_id===state.selectedRegion);
  return `<div class="hero"><div><h1>款式工作台</h1><p>填写任务、选择素材、在同一页预览并生成单色效果图。</p></div><button class="button" data-action="new-task">新建款式</button></div>
    <div class="task-list">${state.tasks.map(t=>`<button class="button ${state.task?.task_id===t.task_id?'primary':''}" data-action="open-task" data-id="${t.task_id}" title="任务 ${esc(t.task_id)}">${esc(t.name)} · ${esc(t.task_id.slice(0,6))}</button><button class="button danger" data-action="delete-task" data-id="${t.task_id}" title="删除此款式">删除</button>`).join('')||'<span class="muted">还没有款式任务</span>'}</div>
    <section class="panel workspace-step"><div class="step-heading"><span>01</span><div><h2>款式任务</h2><p>先填写名称、品类、性别、适龄段和上市季节。</p></div></div>${taskForm()}</section>
    <section class="panel workspace-step"><div class="step-heading"><span>02</span><div><h2>选择基础服装与局部素材</h2><p>素版成对提供正反面；成衣可另选反面照片。两面并排预览，局部素材可移动、缩放、旋转。</p></div></div>${state.task?`<h3>选择基础服装（素版同时选入正反面）</h3>${baseShelf('front')}${backBaseSelector()}${preparationPanel()}<h3>局部素材</h3>${detailGrid()}${detail&&detail.category!=='fabric'?`<label class="inline-note"><input type="checkbox" id="symmetric-mode" ${state.symmetricMode?'checked':''}> 同一视图成对镜像放置${['cuff','pocket'].includes(detail.category)?'（此类默认开启）':''}</label>`:''}${detail?.category==='fabric'?`<label class="inline-note">新面料应用范围 <select class="field" id="new-fabric-scope">${option('region','局部',state.fabricScope)}${option('whole','整件',state.fabricScope)}</select></label>`:''}${selectedDetailActions(detail)}${placementControls()}`:'<p class="muted">先创建款式任务，再选择基础服装和局部素材。</p>'}</section>
    <section class="panel workspace-step"><div class="step-heading"><span>03</span><div><h2>拼贴预览与效果图生成</h2><p>${state.task?`当前任务：${esc(state.task.name)} · 已放置 ${(state.task.placements||[]).length} 处素材。`:''}在画布确定素材位置和尺寸，再填写整件生成要求并检查请求。</p></div></div>${workbenchPreview()}</section>`;}

async function bindAssets(root=content){await Promise.all([...root.querySelectorAll('[data-asset]')].map(async img=>{
  const resultStatus=img.closest('.result-stage')?.querySelector('.result-image-status');
  const showFailure=()=>{if(resultStatus)resultStatus.innerHTML='效果图读取失败。<button class="button" data-action="generation-retry-image">重试</button>';};
  if(resultStatus){img.onload=()=>{resultStatus.hidden=true;};img.onerror=showFailure;}
  try{img.src=await asset(img.dataset.asset);}catch(error){assetLoadError=true;img.alt='图片暂不可读';
    img.closest('.placed')?.classList.add('asset-failed');showFailure();message(`素材图片读取失败：${error.message}`);}
}));}
async function refreshRefineRequestPreview(){
  const controls=content.querySelector('.preview-controls');
  if(!controls)return;
  controls.querySelector('#generation-request-preview')?.remove();
  const markup=generationRequestPreviewPanel();
  if(!markup)return;
  controls.insertAdjacentHTML('beforeend',markup);
  await bindAssets(controls.querySelector('#generation-request-preview'));
}
function refreshGenerationControls(){
  const controls=content.querySelector('.preview-controls');
  if(controls)controls.innerHTML=generationPanel(state.task,state.garmentInstructionDraft,baseIsReady());
}
function syncWorkbenchView(){
  const showResult=generationDisplayMode()==='result';
  const collage=content.querySelector('[data-workbench-view="collage"]');
  const result=content.querySelector('[data-workbench-view="result"]');
  if(collage)collage.hidden=showResult;
  if(result)result.hidden=!showResult;
  content.querySelectorAll('[data-action="generation-tab"]').forEach(button=>{
    const active=button.dataset.mode===(showResult?'result':'collage');
    button.classList.toggle('primary',active);
    button.setAttribute('aria-pressed',String(active));
  });
  refreshGenerationControls();
  if(showResult){setGenerationResultZoom(generationResultZoom());bindRefineCanvas(render);}
}
async function replaceResultView(){
  const wrapper=content.querySelector('[data-workbench-view="result"]');
  if(!wrapper)return;
  const markup=generationResultPanel();
  if(!markup){wrapper.innerHTML='<p class="empty-state">生成后可在这里查看和微调效果图。</p>';return;}
  const epoch=++resultRefreshEpoch;
  const versionId=generationActiveResultId();
  const template=document.createElement('template');template.innerHTML=markup;
  const next=template.content.firstElementChild;
  const image=next.querySelector('#refine-stage > img');
  const imageStatus=next.querySelector('.result-image-status');
  const previous=wrapper.hidden?null:wrapper.querySelector('#result-viewport');
  const scrollLeft=previous?.scrollLeft||0,scrollTop=previous?.scrollTop||0;
  image.onload=()=>{imageStatus.hidden=true;};
  image.onerror=()=>{imageStatus.innerHTML='效果图读取失败。<button class="button" data-action="generation-retry-image">重试</button>';};
  wrapper.replaceChildren(next);
  syncWorkbenchView();
  const viewport=wrapper.querySelector('#result-viewport');
  if(viewport){viewport.scrollLeft=scrollLeft;viewport.scrollTop=scrollTop;}
  try{
    const url=await asset(image.dataset.asset);
    if(epoch!==resultRefreshEpoch||!next.isConnected||state.page!=='workbench'||
        generationActiveResultId()!==versionId)return;
    image.src=url;
    if(image.complete&&image.naturalWidth)imageStatus.hidden=true;
  }catch(error){
    if(epoch!==resultRefreshEpoch||!next.isConnected)return;
    imageStatus.innerHTML='效果图读取失败。<button class="button" data-action="generation-retry-image">重试</button>';
    throw error;
  }
}
async function refreshWorkbenchAfterJob(){
  if(state.page!=='workbench'||!content.querySelector('.preview-workspace'))return render();
  if(generationDisplayMode()==='result'&&content.querySelector(
      '[data-workbench-view="result"] .generated-result')?.dataset.versionId!==
      generationActiveResultId())await replaceResultView();
  else syncWorkbenchView();
}
async function patchPreparationPanel(){
  const old=state.page==='workbench'?content.querySelector('.preparation-panel'):null;
  if(!old)return;
  const template=document.createElement('template');template.innerHTML=preparationPanel();
  const updated=template.content.firstElementChild;if(!updated)return;
  old.replaceWith(updated);await bindAssets(updated);
}
async function alignWorkbenchCanvases(){
  await Promise.all([...content.querySelectorAll('.canvas > img')].map(async img=>{
    try{await img.decode();}catch{return;}
    if(img.naturalWidth>0&&img.naturalHeight>0){
      const canvas=img.parentElement,box=state.preparation?.accepted&&baseNeedsPreparation()?
        {x:0,y:0,w:1,h:1}:guideContentBox(img.naturalWidth,img.naturalHeight);
      canvas.style.aspectRatio=`${img.naturalWidth} / ${img.naturalHeight}`;
      canvas.dataset.contentBox=JSON.stringify(box);
      canvas.querySelectorAll('.placed').forEach(el=>{
        const placement=state.task?.placements.find(p=>p.placement_id===el.dataset.placement);
        if(placement)el.style.cssText=styleRect(guideToImageRect(placement.rect,box))+`;transform:rotate(${placement.rotation_deg||0}deg)`;
      });
    }
  }));
}
function setCanvasView(view){
  if(!['both','front','back'].includes(view))return;
  state.canvasView=view;
  const grid=content.querySelector('.canvas-grid');
  if(!grid)return;
  grid.classList.toggle('focused',view!=='both');
  content.querySelectorAll('[data-canvas-panel]').forEach(panel=>{
    panel.hidden=view!=='both'&&panel.dataset.canvasPanel!==view;
  });
  content.querySelectorAll('[data-action="canvas-view"]').forEach(button=>{
    const selected=button.dataset.view===view;
    button.classList.toggle('primary',selected);
    button.setAttribute('aria-pressed',String(selected));
  });
}
function setCanvasZoom(zoom){
  state.canvasZoom=clamp(zoom,.5,4);
  const viewport=content.querySelector('.canvas-viewport');
  const grid=content.querySelector('.canvas-grid');
  if(!viewport||!grid)return;
  const horizontal=(viewport.scrollLeft+viewport.clientWidth/2)/Math.max(grid.scrollWidth,1);
  const vertical=(viewport.scrollTop+viewport.clientHeight/2)/Math.max(grid.scrollHeight,1);
  grid.style.setProperty('--canvas-width',`${state.canvasZoom*100}%`);
  const label=content.querySelector('#canvas-zoom-value');
  if(label)label.textContent=`${Math.round(state.canvasZoom*100)}%`;
  viewport.scrollLeft=horizontal*grid.scrollWidth-viewport.clientWidth/2;
  viewport.scrollTop=vertical*grid.scrollHeight-viewport.clientHeight/2;
}
async function render(){assetLoadError=false;annotationResizeObserver?.disconnect();annotationResizeObserver=null;if(state.page!=='annotation')clearVerified();document.onkeydown=null;document.querySelectorAll('.sidebar nav button').forEach(b=>b.classList.toggle('active',b.dataset.page===state.page));content.innerHTML=({home:()=>homePage(state.home),inbox,annotation,library,workbench,settings:settingsPage,backup:backupPage})[state.page]();await bindAssets();if(state.page==='annotation')bindDrawing();if(state.page==='workbench'){await alignWorkbenchCanvases();setGenerationResultZoom(generationResultZoom());bindCanvas();bindRefineCanvas(render);}}
async function navigatePage(page){
  try{if(page==='home')state.home=await api('/api/v1/home');state.page=page;await render();}
  catch(error){message(error.message);return;}
}
function refreshPlacementControls(){const panel=content.querySelector('#placement-controls');
  if(panel)panel.replaceWith(document.createRange().createContextualFragment(placementControls()));}

async function saveTask(){const body={name:document.getElementById('task-name').value.trim(),category:document.getElementById('task-category').value,
  gender:document.getElementById('task-gender').value,age_band:document.getElementById('task-age').value,
  launch_season:document.getElementById('task-season').value,view_mode:'front_back',
  base_asset_id:state.task?.base_asset_id||state.pendingBase||null,
  back_base_asset_id:state.task?.back_base_asset_id||null,
  garment_instruction:state.garmentInstructionDraft};
  state.task=state.task?await api(`/api/v1/style-tasks/${state.task.task_id}`,'PATCH',body,state.task.revision):await api('/api/v1/style-tasks','POST',body);
  state.pendingBase=null;await refreshLists();await refreshTask();await loadGeneration(state.task.task_id);}
async function selectBase(id,view='front'){if(!state.task){state.pendingBase=id;state.page='workbench';return;}
  state.preparationConfirm=false;state.preparationError='';
  const t=state.task;state.task=await api(`/api/v1/style-tasks/${t.task_id}`,'PATCH',{name:t.name,category:t.category,
    gender:t.gender,age_band:t.age_band,launch_season:t.launch_season,view_mode:'front_back',
    base_asset_id:view==='front'?id:t.base_asset_id,
    back_base_asset_id:view==='back'?id:view==='front'&&id!==t.base_asset_id?null:t.back_base_asset_id||null,
    garment_instruction:t.garment_instruction||''},t.revision);
  await loadPreparation();clearGenerationPreview();}
async function addPlacement(view,rect){if(!baseIsReady())throw new Error('请先选择基础服装并确认成衣转化结果。');
  const region=state.details.find(x=>x.region_id===state.selectedRegion);if(!region)throw new Error('请先选择局部素材。');
  const symmetric=state.symmetricMode&&region.category!=='fabric';
  if(symmetric)rect=constrainSymmetricRect(rect,rect.x+rect.w/2<.5?'left':'right');
  const result=await api(`/api/v1/style-tasks/${state.task.task_id}/placement-groups`,'POST',{region_id:region.region_id,
    target_view:view,rect,mode:region.category==='fabric'?'fabric':'detail',
    scope:region.category==='fabric'?state.fabricScope:'region',instruction:'',
    paired:symmetric,other_view:state.otherViewMode&&state.task.view_mode==='front_back'});
  state.activePlacement=result.placements[0].placement_id;await refreshTask();}
async function updatePlacement(p,changes){const taskId=state.task.task_id;
  const saved=await api(`/api/v1/style-tasks/${taskId}/placements/${p.placement_id}`,'PATCH',{
  region_id:p.region_id,target_view:p.target_view,rect:p.rect,mode:p.mode,scope:p.scope,
  instruction:p.instruction||'',z_index:p.z_index||0,rotation_deg:p.rotation_deg||0,
  body_side:p.body_side||null,...changes},p.revision);
  if(state.task?.task_id===taskId){
    state.task.placements=state.task.placements.map(item=>{
      if(item.placement_id===p.placement_id)return {...item,...saved};
      if(p.symmetry_pair_id&&item.symmetry_pair_id===p.symmetry_pair_id&&(changes.rect||changes.rotation_deg!==undefined))
        return {...item,rect:mirrorRect(saved.rect),rotation_deg:-saved.rotation_deg,revision:item.revision+1};
      return item;});
    clearGenerationPreview();
    try{await refreshTask();}catch(error){message(`位置已保存，任务刷新失败：${error.message}`);}
  }
  return saved;}

function bindDrawing(){const wrap=content.querySelector('.image-wrap'),img=wrap.querySelector('img'),layer=wrap.querySelector('.annotation-layer'),box=wrap.querySelector('#draft-box');let start=null,verifySerial=0,paintFrame=0;
  const stage=content.querySelector('.image-stage');
  const verified=content.querySelector('#verified-crop'),live=content.querySelector('#selection-crop');
  const cropStatus=content.querySelector('#crop-status');
  function size(){if(!img.naturalWidth||!stage.clientWidth||!stage.clientHeight)return;
    const fitted=fitImageSize(img.naturalWidth,img.naturalHeight,stage.clientWidth,stage.clientHeight,state.zoom);
    wrap.style.width=`${fitted.width}px`;wrap.style.height=`${fitted.height}px`;}
  stage.addEventListener('annotation-resize',size);
  annotationResizeObserver=new ResizeObserver(size);annotationResizeObserver.observe(stage);
  if(img.naturalWidth){size();if(state.draft){show(state.draft);verifyCrop();}}
  else img.onload=()=>{size();if(state.draft){show(state.draft);verifyCrop();}};
  function paintMask(rect){const parts={top:{x:0,y:0,w:1,h:rect?.y||0},
      left:{x:0,y:rect?.y||0,w:rect?.x||0,h:rect?.h||0},
      right:{x:rect?rect.x+rect.w:0,y:rect?.y||0,w:rect?1-rect.x-rect.w:0,h:rect?.h||0},
      bottom:{x:0,y:rect?rect.y+rect.h:0,w:1,h:rect?1-rect.y-rect.h:0}};
    for(const [side,part] of Object.entries(parts)){const shade=layer.querySelector(`.shade-${side}`);
      shade.hidden=!rect;if(rect)shade.style.cssText=styleRect(part);}}
  function paintCrop(rect){
    const panel=content.querySelector('#selection-preview'),canvas=content.querySelector('#selection-crop');
    if(!rect||!img.naturalWidth||!img.naturalHeight){panel.hidden=true;return;}
    const left=Math.floor(rect.x*img.naturalWidth),top=Math.floor(rect.y*img.naturalHeight);
    const right=Math.ceil((rect.x+rect.w)*img.naturalWidth);
    const bottom=Math.ceil((rect.y+rect.h)*img.naturalHeight);
    const width=Math.max(1,right-left),height=Math.max(1,bottom-top);
    const preview=previewCanvasSize(width,height);
    canvas.width=preview.width;canvas.height=preview.height;
    canvas.getContext('2d').drawImage(img,left,top,width,height,0,0,canvas.width,canvas.height);
    panel.hidden=false;
  }
  function scheduleCrop(rect){cancelAnimationFrame(paintFrame);
    paintFrame=requestAnimationFrame(()=>{if(wrap.isConnected)paintCrop(rect);});}
  function show(rect){verifySerial++;clearVerified();verified.hidden=true;live.hidden=false;
    state.draft=rect;box.style.cssText=styleRect(rect);box.hidden=false;paintMask(rect);scheduleCrop(rect);
    content.querySelector('#selection-size').textContent=`${Math.round(rect.w*img.naturalWidth)} × ${Math.round(rect.h*img.naturalHeight)} px`;
    content.querySelector('[data-action="reset-selection"]').disabled=false;
    cropStatus.textContent='松开鼠标后核对最终入库裁图。';updateSave();}
  function valid(rect){return rect&&rect.w*img.naturalWidth>=8&&rect.h*img.naturalHeight>=8;}
  function updateSave(){const save=content.querySelector('[data-action="save-region"]');if(save)save.disabled=!valid(state.verifiedRect);}
  async function verifyCrop(){
    if(!valid(state.draft)){updateSave();return;}
    const visible=box.getBoundingClientRect(),surface=layer.getBoundingClientRect();
    const image=img.getBoundingClientRect();
    if(Math.abs(image.left-surface.left)>1||Math.abs(image.top-surface.top)>1||
       Math.abs(image.width-surface.width)>1||Math.abs(image.height-surface.height)>1){
      cropStatus.textContent='图片与框选层未对齐，请调整查看比例后重试。';updateSave();return;}
    const rect=rectFromPointer({x:visible.left,y:visible.top},
      {x:visible.right,y:visible.bottom},surface);
    if(!valid(rect)){cropStatus.textContent='选区过小，请重新调整。';updateSave();return;}
    state.draft=rect;box.style.cssText=styleRect(rect);
    const version=++verifySerial;clearVerified();const epoch=state.previewEpoch;updateSave();
    cropStatus.textContent='正在核对与素材库完全一致的裁图…';
    try{const url=await previewRegion(state.image.image_id,rect);
      if(version!==verifySerial||epoch!==state.previewEpoch){URL.revokeObjectURL(url);return;}
      state.verifiedRect=rect;state.verifiedPreviewUrl=url;
      verified.src=url;verified.hidden=false;live.hidden=true;
      cropStatus.textContent=`已核对完整选区：${Math.ceil((rect.x+rect.w)*img.naturalWidth)-Math.floor(rect.x*img.naturalWidth)} × ${Math.ceil((rect.y+rect.h)*img.naturalHeight)-Math.floor(rect.y*img.naturalHeight)} 像素。保存后素材库使用同一裁图。`;
      updateSave();
    }catch(error){if(version===verifySerial){cropStatus.textContent=`裁图核对失败：${error.message}`;updateSave();}}
  }
  layer.onpointerdown=event=>{if(event.button!==0||!img.naturalWidth||start)return;event.preventDefault();
    const dir=event.target.closest('.resize-handle')?.dataset.dir;
    const mode=dir?'resize':event.target.closest('#draft-box')?'move':'draw';
    start={pointerId:event.pointerId,x:event.clientX,y:event.clientY,mode,dir,rect:state.draft?{...state.draft}:null};
    layer.setPointerCapture(event.pointerId);};
  layer.onpointermove=event=>{if(!start||event.pointerId!==start.pointerId)return;let rect;
    const surface=layer.getBoundingClientRect();
    if(start.mode==='draw')rect=rectFromPointer(start,{x:event.clientX,y:event.clientY},surface);
    else {const dx=(event.clientX-start.x)/surface.width,dy=(event.clientY-start.y)/surface.height;
      const old=start.rect;
      if(start.mode==='resize'){
        let left=old.x,top=old.y,right=old.x+old.w,bottom=old.y+old.h;
        if(start.dir.includes('w'))left=clamp(old.x+dx,0,right-8/img.naturalWidth);
        if(start.dir.includes('e'))right=clamp(old.x+old.w+dx,left+8/img.naturalWidth,1);
        if(start.dir.includes('n'))top=clamp(old.y+dy,0,bottom-8/img.naturalHeight);
        if(start.dir.includes('s'))bottom=clamp(old.y+old.h+dy,top+8/img.naturalHeight,1);
        rect={x:left,y:top,w:right-left,h:bottom-top};
      }else rect={...old,x:clamp(old.x+dx,0,1-old.w),y:clamp(old.y+dy,0,1-old.h)};}
    show(rect);};
  layer.onpointerup=event=>{if(!start||event.pointerId!==start.pointerId)return;
    layer.onpointermove(event);const previous=start.rect;start=null;
    if(!valid(state.draft)){state.draft=null;box.hidden=true;paintMask(null);scheduleCrop(null);updateSave();
      content.querySelector('[data-action="reset-selection"]').disabled=true;
      if(previous){show(previous);verifyCrop();}return;}
    else verifyCrop();};
  layer.onpointercancel=event=>{if(!start||event.pointerId!==start.pointerId)return;
    const previous=start.rect;start=null;verifySerial++;clearVerified();state.draft=null;
    box.hidden=true;paintMask(null);scheduleCrop(null);updateSave();
    content.querySelector('[data-action="reset-selection"]').disabled=true;
    if(previous){show(previous);verifyCrop();}};
  document.onkeydown=event=>{if(state.page!=='annotation')return;
    if(event.key==='Escape'){verifySerial++;state.draft=null;clearVerified();box.hidden=true;paintMask(null);scheduleCrop(null);updateSave();
      content.querySelector('[data-action="reset-selection"]').disabled=true;}
    if(event.key==='Enter'&&valid(state.verifiedRect)&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName)){
      content.querySelector('[data-action="save-region"]')?.click();}};
}

function bindCanvas(){content.querySelectorAll('.canvas').forEach(canvas=>{
  const contentBox=canvas.dataset.contentBox?JSON.parse(canvas.dataset.contentBox):{x:0,y:0,w:1,h:1};
  canvas.querySelectorAll('.placed').forEach(el=>{let pointerId=null,saving=false;
    el.oncontextmenu=event=>event.preventDefault();
    el.onpointerdown=event=>{if(event.button!==0||pointerId!==null||saving)return;
      event.preventDefault();event.stopPropagation();
      const p=state.task.placements.find(x=>x.placement_id===el.dataset.placement);if(!p)return;
      state.activePlacement=p.placement_id;
      canvas.querySelectorAll('.placed').forEach(item=>item.classList.toggle('active',item===el));
      refreshPlacementControls();
      const resizing=Boolean(event.target.closest('.handle'));
      const rotating=Boolean(event.target.closest('.rotate-handle'));
      const start={x:event.clientX,y:event.clientY},original=guideToImageRect(p.rect,contentBox);
      const partner=p.symmetry_pair_id?state.task.placements.find(x=>x.symmetry_pair_id===p.symmetry_pair_id&&x.placement_id!==p.placement_id):null;
      const partnerEl=partner?canvas.querySelector(`[data-placement="${partner.placement_id}"]`):null;
      const side=original.x+original.w/2<.5?'left':'right';
      const bounds=canvas.getBoundingClientRect();let current=original,currentAngle=p.rotation_deg||0;
      const centre={x:bounds.left+(original.x+original.w/2)*bounds.width,
        y:bounds.top+(original.y+original.h/2)*bounds.height};
      const startAngle=Math.atan2(event.clientY-centre.y,event.clientX-centre.x)*180/Math.PI;
      pointerId=event.pointerId;el.setPointerCapture(pointerId);
      function paint(rect,angle){el.style.cssText=styleRect(rect)+`;transform:rotate(${angle}deg)`;
        if(partnerEl)partnerEl.style.cssText=styleRect(mirrorRect(rect))+`;transform:rotate(${-angle}deg)`;}
      function restore(){el.style.cssText=styleRect(original)+`;transform:rotate(${p.rotation_deg||0}deg)`;
        if(partnerEl)partnerEl.style.cssText=styleRect(guideToImageRect(partner.rect,contentBox))+`;transform:rotate(${partner.rotation_deg||0}deg)`;}
      function cleanup(){el.onpointermove=null;el.onpointerup=null;el.onpointercancel=null;el.onlostpointercapture=null;
        if(el.hasPointerCapture(pointerId))el.releasePointerCapture(pointerId);
        pointerId=null;}
      function move(ev){if(ev.pointerId!==pointerId)return;
        const dx=(ev.clientX-start.x)/bounds.width,dy=(ev.clientY-start.y)/bounds.height;
        if(rotating){const angle=Math.atan2(ev.clientY-centre.y,ev.clientX-centre.x)*180/Math.PI;
          currentAngle=Math.round(clamp((p.rotation_deg||0)+angle-startAngle,-180,180));}
        else{current=resizing?resizePlacementRect(original,dx,dy):movePlacementRect(original,dx,dy);
          if(partner)current=constrainSymmetricRect(current,side);}
        paint(current,currentAngle);}
      let finished=false;
      function abort(ev){if(finished||ev.pointerId!==pointerId)return;
        finished=true;cleanup();restore();}
      async function finish(ev){if(finished||ev.pointerId!==pointerId)return;
        if(ev.pointerType==='mouse'&&(ev.button!==0||ev.buttons!==0)){abort(ev);return;}
        finished=true;ev.preventDefault();ev.stopPropagation();cleanup();
        // Only a normal primary-button release commits the last visible position.
        if(JSON.stringify(current)===JSON.stringify(original)&&currentAngle===(p.rotation_deg||0))return;
        saving=true;
        message('正在保存局部素材位置…');
        try{await updatePlacement(p,{rect:imageToGuideRect(current,contentBox),rotation_deg:currentAngle});
          refreshPlacementControls();
          const controls=content.querySelector('.preview-controls');
          if(controls)controls.innerHTML=generationPanel(state.task,state.garmentInstructionDraft,baseIsReady());
          message('局部素材位置、尺寸与角度已保存。');}
        catch(error){restore();message(`局部素材调整未保存：${error.message}`);}
        finally{saving=false;}}
      el.onpointermove=move;
      el.onpointerup=finish;
      el.onpointercancel=abort;
      el.onlostpointercapture=abort;
    };});});}

content.addEventListener('click',async event=>{const button=event.target.closest('[data-action],[data-page]');if(!button)return;
  const action=button.dataset.action,id=button.dataset.id;
  if(button.dataset.page){state.returnAfterConfig=button.dataset.page==='settings'&&Boolean(button.closest('.preparation-panel'));
    navigatePage(button.dataset.page);return;}
  if(action==='backup-export'){button.disabled=true;try{
    const result=await api('/api/v1/backups/export','POST');
    await download(result.download_url,'Montage.montage-backup');message('备份已导出。');
  }catch(error){message(error.message);}finally{button.disabled=false;}return;}
  if(action==='backup-validate'){const file=content.querySelector('#backup-file')?.files?.[0];
    if(!file){message('请先选择备份文件。');return;}
    button.disabled=true;try{const form=new FormData();form.append('file',file);
      state.backupValidation=await api('/api/v1/backups/validate','POST',form);
      await render();message('备份校验通过，可以选择恢复方式。');
    }catch(error){state.backupValidation=null;message(error.message);}finally{button.disabled=false;}return;}
  if(action==='backup-restore'){const checked=state.backupValidation,mode=button.dataset.mode;
    if(!checked)return;
    const counts=checked.manifest.db_counts;
    const note=mode==='replace'?'会先保存当前数据的回退备份，再切换到恢复的数据。':'会保留当前数据目录，并在重启后切换到恢复的数据。';
    if(!confirm(`确认恢复？${note}\n历史来源 ${counts.collection_source||0}，商品 ${counts.source_product||0}，图片 ${counts.source_image||0}，款式 ${counts.design_task||0}。\n恢复后需要重新填写模型密钥。`))return;
    button.disabled=true;try{await api('/api/v1/backups/restore','POST',{
      validation_id:checked.validation_id,archive_sha256:checked.archive_sha256,mode,confirm:true});
      state.backupValidation=null;await render();message('恢复已完成。请关闭并重新启动 Montage，数据将在下次启动时切换。');
    }catch(error){message(error.message);}finally{button.disabled=false;}return;}
  if(action==='generation-retry-image'){clearAssets();run(async()=>{},null);return;}
  if(action==='canvas-view'){setCanvasView(button.dataset.view);return;}
  if(action==='generation-refine-preview'||(action==='generation-dismiss'&&generationDisplayMode()==='result')){
    button.disabled=true;
    try{
      await generationAction(action,button,state.task,render,message);
      await refreshRefineRequestPreview();
    }catch(error){message(error.message);}
    finally{button.disabled=false;}
    return;
  }
  if(['generation-tab','generation-select-version','generation-delete-region',
      'generation-preview','generation-submit','generation-download'].includes(action)){
    button.disabled=true;
    try{
      if(action==='generation-preview')await saveTask();
      if(action==='generation-select-version'&&button.dataset.id===content.querySelector(
        '.result-version-row .button.primary')?.dataset.id)return;
      await generationAction(action,button,state.task,refreshWorkbenchAfterJob,message);
      if(action==='generation-select-version')await replaceResultView();
      else if(action==='generation-tab')syncWorkbenchView();
      else if(action==='generation-delete-region'){
        const removed=Number(button.dataset.index),stage=content.querySelector('#refine-stage');
        stage?.querySelector(`.refine-box[data-index="${removed}"]`)?.remove();
        stage?.querySelectorAll('.refine-box[data-index]').forEach(box=>{
          const index=Number(box.dataset.index);
          if(index>removed){box.dataset.index=String(index-1);
            const label=box.querySelector('span');if(label)label.textContent=String.fromCharCode(64+index);}
        });
        refreshGenerationControls();
      }else if(action==='generation-preview'){
        refreshGenerationControls();
        const preview=content.querySelector('#generation-request-preview');
        if(preview)await bindAssets(preview);
      }else if(action==='generation-submit')refreshGenerationControls();
    }catch(error){message(error.message);}
    finally{button.disabled=false;}
    return;
  }
  if(action?.startsWith('generation-')){
    run(async()=>{
      await generationAction(action,button,state.task,render,message);
      if(action==='generation-save-config'&&state.returnAfterConfig){state.page='workbench';state.returnAfterConfig=false;}
    },null).then(ok=>{if(ok&&action==='generation-regenerate')
      content.querySelector('.canvas-viewport')?.scrollIntoView({behavior:'smooth',block:'center'});});return;
  }
  if(action==='upload'){upload.click();return;}
  if(action==='inbox-filter'){state.inboxFilter=button.dataset.filter;render();return;}
  if(action==='inbox-archive-all'){
    if(!confirm('您确认归档当前页面所有图片？'))return;
    run(async()=>{const result=await api('/api/v1/inbox/archive-all-pending','POST');
      await refreshLists();message(`已归档 ${result.cards} 张卡片、${result.images} 张图片。`);},null);return;}
  if(action==='inbox-delete-all'){
    if(!confirm('您确认删除当前页面所有图片？删除后无法还原。已标注的素材会保留在素材库。'))return;
    run(async()=>{const result=await api('/api/v1/inbox/archived','DELETE');
      await refreshLists();message(`已删除 ${result.deleted_cards} 张卡片、${result.deleted_images} 张图片；素材库中的标注已保留。${result.skipped_cards?'有 '+result.skipped_cards+' 张卡片因素材图尚未保存而保留。':''}${result.files_failed_to_remove?'有 '+result.files_failed_to_remove+' 个本地文件未能清理。':''}`);},null);return;}
  if(action==='library-clear'){
    if(!confirm('您确认删除素材库中所有未被款式引用且未设为永久标记的局部素材和成衣素材？永久标记、在建款式引用的素材与素版会保留。删除后无法还原。'))return;
    run(async()=>{const result=await api('/api/v1/library/marked-assets','DELETE');
      await refreshLists();message(`已删除 ${result.deleted} 个素材；保留 ${result.skipped_permanent} 个永久素材、${result.skipped_in_use} 个被款式引用的素材和全部素版。`);},null);return;}
  if(action==='download-cover'){run(()=>download(`/api/v1/images/${id}/download`,`montage-${id}.png`),null);return;}
  if(action==='view'){run(()=>openAnnotation(id),null);return;}
  if(action==='annotation-image'||action==='annotation-prev'||action==='annotation-next'){
    if(state.draft&&!confirm('当前选区尚未保存。确定切换图片？'))return;
    const group=inboxGroup(state.image),current=group.findIndex(x=>x.image_id===state.image.image_id);
    const target=action==='annotation-image'?id:group[current+(action==='annotation-prev'?-1:1)]?.image_id;
    if(target)run(()=>openAnnotation(target),null);return;}
  if(action==='annotation-complete'){
    if(state.draft){message('请先保存或取消当前选区。');return;}
    run(async()=>{const original=state.image;
      await api(`/api/v1/images/${original.image_id}/review`,'POST');await refreshLists();
      const next=inboxGroup(original).find(x=>!x.reviewed&&!x.archived);
      if(next)await openAnnotation(next.image_id);
      else {state.page='inbox';state.image=null;state.regions=[];}},'本张已完成。');return;}
  if(action==='annotation-archive'){
    if(!confirm(state.draft?'当前选区尚未保存。确定丢弃选区并归档这件商品？':'将这件商品剩余图片暂不标注并归档？'))return;
    run(async()=>{await api(`/api/v1/images/${state.image.image_id}/archive-group`,'POST');
      await refreshLists();clearVerified();state.draft=null;state.image=null;state.regions=[];state.page='inbox';},'商品已归档。');return;}
  if(action==='annotation-delete-image'){
    if(!confirm('删除当前这张收件箱图片？已标注素材会保留在素材库。'))return;
    run(async()=>{const original=state.image;await api(`/api/v1/images/${original.image_id}`,'DELETE');
      await refreshLists();const next=inboxGroup(original)[0];
      if(next)await openAnnotation(next.image_id);
      else {state.page='inbox';state.image=null;state.regions=[];}},'图片已删除。');return;}
  if(action==='back-inbox'){if(state.draft&&!confirm('当前选区尚未保存。确定丢弃并返回收件箱？'))return;
    run(async()=>{await refreshLists();clearVerified();state.draft=null;state.editingRegionId=null;state.page='inbox';state.image=null;});return;}
  if(action==='download-image'){run(()=>download(`/api/v1/images/${state.image.image_id}/download`,`montage-${state.image.image_id}.png`));return;}
  if(action==='reset-selection'){state.draft=null;clearVerified();render();return;}
  if(action==='remove-image'){if(!confirm('删除这张未标记图片？'))return;run(async()=>{await api(`/api/v1/images/${id}`,'DELETE');await refreshLists();});return;}
  if(action==='edit-region'){const selected=state.regions.find(r=>r.region_id===id);if(!selected)return;clearVerified();
    state.editingRegionId=id;state.draft={...selected.rect};render();return;}
  if(action==='cancel-region-edit'){clearVerified();state.editingRegionId=null;state.draft=null;render();return;}
  if(action==='save-region'){run(async()=>{if(!state.verifiedRect)throw new Error('请等待裁图核对完成后再保存。');
    const payload={rect:state.verifiedRect,category:document.getElementById('region-category').value,
      label:document.getElementById('region-label').value,
      is_permanent:document.getElementById('region-permanent').checked};
    const editing=state.regions.find(r=>r.region_id===state.editingRegionId);
    if(editing)await api(`/api/v1/regions/${editing.region_id}`,'PATCH',payload,editing.revision);
    else await api(`/api/v1/images/${state.image.image_id}/regions`,'POST',payload);
    state.regions=await api(`/api/v1/images/${state.image.image_id}/regions`);
    state.draft=null;state.editingRegionId=null;clearVerified();clearAssets();await refreshLists();});return;}
  if(action==='delete-region'){const region=state.regions.find(item=>item.region_id===id);
    if(region?.is_permanent&&!confirm('确认删除这个永久保存的素材？删除后无法还原。'))return;
    run(async()=>{await api(`/api/v1/regions/${id}`,'DELETE',null,Number(button.dataset.revision));
    state.regions=await api(`/api/v1/images/${state.image.image_id}/regions`);await refreshLists();});return;}
  if(action==='new-task'){run(async()=>{state.task=null;state.preparation=null;state.preparationConfirm=false;state.preparationError='';state.pendingBase=null;state.selectedRegion=null;state.activePlacement=null;state.garmentInstructionDraft='';state.page='workbench';await loadGeneration(null);},null);return;}
  if(action==='open-task'){run(async()=>{state.task=await openTwoViewTask(id);state.preparationConfirm=false;state.preparationError='';state.garmentInstructionDraft=state.task.garment_instruction||'';state.activePlacement=null;clearGenerationPreview();await Promise.all([loadGeneration(id),loadPreparation()]);state.page='workbench';});return;}
  if(action==='save-task'){run(saveTask);return;}
  if(action==='delete-task'){if(!confirm('确认永久删除这个款式任务及其拼贴、预览和效果图？删除后无法还原。已保存的素材不会因此删除。'))return;
    run(async()=>{const task=await api(`/api/v1/style-tasks/${id}`);
      let result;
      try{result=await api(`/api/v1/style-tasks/${id}`,'DELETE',null,task.revision);}
      catch(error){if(error.message==='TASK_JOB_RUNNING')throw new Error('该款式正在生成或处理，请等待完成后再删除。');throw error;}
      if(state.task?.task_id===id){state.task=null;state.preparation=null;state.activePlacement=null;state.garmentInstructionDraft='';await loadGeneration(null);}
      await refreshLists();message(result.files_failed_to_remove?
        `款式任务已删除，但有 ${result.files_failed_to_remove} 个文件未能清除。`:'款式任务已永久删除。');},null);return;}
  if(action==='select-base'){run(()=>selectBase(id,button.dataset.view||'front'));return;}
  if(action==='clear-back-base'){run(async()=>{const t=state.task;state.task=await api(`/api/v1/style-tasks/${t.task_id}`,'PATCH',{
    name:t.name,category:t.category,gender:t.gender,age_band:t.age_band,launch_season:t.launch_season,
    view_mode:t.view_mode,base_asset_id:t.base_asset_id,back_base_asset_id:null,
    garment_instruction:t.garment_instruction||''},t.revision);await loadPreparation();clearGenerationPreview();});return;}
  if(action==='start-preparation'){state.preparationError='';state.preparationConfirm=true;render();return;}
  if(action==='cancel-preparation'){state.preparationConfirm=false;render();return;}
  if(action==='confirm-preparation'){if(state.preparationSubmitting)return;
    state.preparationSubmitting=true;button.disabled=true;
    run(async()=>{const id=document.getElementById('preparation-provider')?.value;
    const chosen=availableConfigs('prepare').find(p=>p.config_id===id);
    if(!chosen)throw new Error('请先选择已启用的成衣转化配置。');
    try{state.preparation=await api(`/api/v1/style-tasks/${state.task.task_id}/base-preparation`,'POST',{
      provider_id:chosen.config_id,model_id:chosen.model_id});}
    catch(error){state.preparationError=error.message;await render();throw error;}
    state.preparationConfirm=false;state.preparationError='';
    const taskId=state.task.task_id;
    const poll=async()=>{if(state.task?.task_id!==taskId)return;
      try{const before=state.preparation;await loadPreparation();
        if(before?.status!==state.preparation.status||before?.preparation_id!==state.preparation.preparation_id)
          await patchPreparationPanel();
        if(['queued','running'].includes(state.preparation.status))setTimeout(poll,1800);}catch(error){message(error.message);}};
    setTimeout(poll,1800);},'已提交成衣转化，请等待结果并确认。').finally(()=>{state.preparationSubmitting=false;});return;}
  if(action==='refresh-preparation'){run(loadPreparation,null);return;}
  if(action==='accept-preparation'){run(async()=>{await api(`/api/v1/style-tasks/${state.task.task_id}/base-preparation/${id}/accept`,'POST');
    clearAssets();await refreshTask();},'平面底稿已确认，可以开始添加素材。');return;}
  if(action==='select-detail'){state.selectedRegion=id;
    const category=state.details.find(x=>x.region_id===id)?.category;
    state.symmetricMode=['cuff','pocket'].includes(category);
    state.otherViewMode=state.task?.view_mode==='front_back'&&['collar','cuff','hem','fabric'].includes(category);
    render();return;}
  if(action==='place-detail'){const view=button.dataset.view;state.canvasView=view;
    run(()=>addPlacement(view,centeredPlacementRect()),`已加入${view==='front'?'正面':'背面'}预览，请在画布上调整位置。`)
      .then(ok=>{if(ok)content.querySelector('.preview-stage')?.scrollIntoView({behavior:'smooth',block:'center'});});return;}
  if(action==='focus-placement'){state.activePlacement=id;
    const place=state.task?.placements.find(p=>p.placement_id===id);
    if(place)setCanvasView(place.target_view);
    content.querySelectorAll('.placed').forEach(el=>el.classList.toggle('active',el.dataset.placement===id));
    refreshPlacementControls();return;}
  if(action==='duplicate-placement'){run(async()=>{const p=state.task.placements.find(x=>x.placement_id===id);
    const copy=await api(`/api/v1/style-tasks/${state.task.task_id}/placements`,'POST',{
      region_id:p.region_id,target_view:p.target_view,rect:{...p.rect,x:clamp(p.rect.x+.05,0,1-p.rect.w),
      y:clamp(p.rect.y+.05,0,1-p.rect.h)},mode:p.mode,scope:p.scope,instruction:p.instruction,
      z_index:p.z_index||0,rotation_deg:p.rotation_deg||0});
    state.activePlacement=copy.placement_id;await refreshTask();});return;}
  if(action==='delete-placement'){run(async()=>{const p=state.task.placements.find(x=>x.placement_id===id);
    await api(`/api/v1/style-tasks/${state.task.task_id}/placements/${id}`,'DELETE',null,p.revision);
    if(state.activePlacement===id)state.activePlacement=null;await refreshTask();});return;}
  if(action==='unlink-placement'){run(async()=>{const p=state.task.placements.find(x=>x.placement_id===state.activePlacement);
    await api(`/api/v1/style-tasks/${state.task.task_id}/placements/${p.placement_id}/unlink`,'POST',null,p.revision);
    await refreshTask();});return;}
  if(action==='save-placement'){run(async()=>{const p=state.task.placements.find(x=>x.placement_id===state.activePlacement);
    await updatePlacement(p,{instruction:document.getElementById('placement-instruction').value,
      scope:document.getElementById('placement-scope')?.value||p.scope,
      rotation_deg:Number(document.getElementById('placement-rotation').value)});});return;}
});
content.addEventListener('change',event=>{if(event.target.id==='new-fabric-scope')state.fabricScope=event.target.value;
  if(event.target.id==='symmetric-mode')state.symmetricMode=event.target.checked;
  if(event.target.id==='other-view-mode')state.otherViewMode=event.target.checked;
  if(event.target.id==='image-provider'){generationInput(event);refreshGenerationControls();}
  if(event.target.id==='refine-provider'){generationInput(event);refreshGenerationControls();}
  if(event.target.id==='preparation-provider'){state.preparationConfigId=event.target.value;state.preparationError='';render();}
  if(event.target.id==='setting-provider')generationInput(event);});
content.addEventListener('input',event=>{
  if(event.target.id==='image-zoom'){state.zoom=Number(event.target.value)/100;
  content.querySelector('.image-stage')?.dispatchEvent(new Event('annotation-resize'));
  content.querySelector('label[for="image-zoom"]').textContent=`查看比例 ${Math.round(state.zoom*100)}%`;}
  if(event.target.id==='canvas-zoom')setCanvasZoom(Number(event.target.value)/100);
  if(event.target.id==='result-zoom')setGenerationResultZoom(Number(event.target.value)/100);
  if(event.target.id==='generation-instruction')state.garmentInstructionDraft=event.target.value;
  generationInput(event);});
upload.onchange=()=>{if(!upload.files?.length)return;const files=[...upload.files];run(async()=>{
  let failed=0;
  for(const file of files){const form=new FormData();form.append('file',file);
    try{await api('/api/v1/uploads','POST',form);}catch{failed++;}}
  upload.value='';await refreshLists();state.page='inbox';
  message(failed?`${failed} 张图片上传失败，其余已保留。`:`已上传 ${files.length} 张图片。`);},null);};
document.querySelectorAll('.sidebar nav button').forEach(button=>button.onclick=()=>{
  state.returnAfterConfig=false;navigatePage(button.dataset.page);});
try{await startSession();const [,,home]=await Promise.all([refreshLists(),loadGeneration(null),api('/api/v1/home')]);state.home=home;await render();
  if(!assetLoadError)message('本地数据已就绪。');}catch(error){message(error.message);}
