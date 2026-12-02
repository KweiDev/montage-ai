const escapeHtml=value=>String(value??'').replace(/[&<>"']/g,c=>({
  '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
}[c]));
const categoryLabel={vest:'背心',short_sleeve_tee:'短袖 T 恤',long_sleeve_tee:'长袖 T 恤',
  sweatshirt:'卫衣',sweater:'毛衣',coat:'外套',shirt:'衬衫',skirt:'半身裙',
  pants:'裤子',dress:'连衣裙',other:'其他'};
const dayLabel=['一','二','三','四','五','六','日'];

function dateLabel(value){
  const date=new Date(value);
  return Number.isNaN(date.getTime())?'':date.toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'});
}
function metric(label,number,week,caption,mark){
  return `<article class="home-metric"><div class="home-metric-top"><span>${label}</span><span class="home-metric-mark" aria-hidden="true">${mark}</span></div>
    <strong>${number}</strong><small>${caption}</small><div class="home-metric-foot"><b>本周 +${week}</b><span>按当前本地月份统计</span></div></article>`;
}
function resultCards(results){
  if(!results.length)return '<div class="home-empty"><strong>还没有效果图</strong><p>在款式工作台生成第一张效果图后，这里会展示最近的款式成果。</p><button class="button primary" data-page="workbench">前往款式工作台</button></div>';
  return results.map(item=>`<button class="home-work" data-action="open-task" data-id="${escapeHtml(item.task_id)}" aria-label="打开款式 ${escapeHtml(item.task_name)}">
    <span class="home-work-art"><img data-asset="${escapeHtml(item.asset_url)}" alt="${escapeHtml(item.task_name)}的最新效果图"></span>
    <span class="home-work-body"><b title="${escapeHtml(item.task_name)}">${escapeHtml(item.task_name)}</b>
      <small>${escapeHtml(categoryLabel[item.category]||'款式')} · ${escapeHtml(dateLabel(item.created_at))} 生成</small>
      <span class="home-work-tag">第 ${Number(item.version_number)} 版效果图</span></span></button>`).join('');
}
function activityChart(days){
  if(!days.some(day=>day.events))return '<div class="home-no-activity">本周还没有新的归档、素材或效果图记录。</div>';
  const max=Math.max(...days.map(day=>day.events),1);
  const bars=days.map((day,i)=>{
    const height=day.events?Math.max(14,Math.round(day.events/max*96)):4;
    const x=10+i*43;
    return `<rect class="${day.events?'active':''}" x="${x}" y="${120-height}" width="25" height="${height}" rx="5"><title>${escapeHtml(day.date)}：${day.events} 项记录</title></rect>`;
  }).join('');
  return `<div class="home-bars"><svg viewBox="0 0 300 120" preserveAspectRatio="none" role="img" aria-label="本周逐日工作记录数量">${bars}</svg></div>
    <div class="home-days">${dayLabel.map(day=>`<span>${day}</span>`).join('')}</div>`;
}
function eventCards(events){
  if(!events.length)return '<p class="home-no-events">还没有工作记录。开始整理灵感、保存素材或生成效果图后会出现工作足迹。</p>';
  return events.map(event=>{
    const name=event.kind==='result'?'生成效果图':event.kind==='material'?'保存局部素材':'归档灵感图片';
    const target=event.kind==='result'&&event.task_id
      ?`data-action="open-task" data-id="${escapeHtml(event.task_id)}"`
      :`data-page="${event.kind==='material'?'library':'inbox'}"`;
    return `<button class="home-event" ${target}><b>${escapeHtml(dateLabel(event.created_at))} · ${name}</b>
      <small>${escapeHtml(event.label)}</small></button>`;
  }).join('');
}

export function homePage(home){
  if(!home)return '<div class="empty-state">正在读取首页成果…</div>';
  const [year,month]=home.month.split('-');
  const metrics=home.metrics;
  return `<div class="home-page">
    <div class="home-hero"><div><span class="home-eyebrow">YOUR WORK, IN MOTION</span>
      <h1>让每一次创作，都有迹可循</h1>
      <p>看看已经生成的效果图，也看看灵感如何一步步变成设计。</p></div>
      <span class="home-period">${escapeHtml(year)} 年 ${Number(month)} 月 · 本月成果</span></div>
    <div class="home-metrics">
      ${metric('有新效果图的款式',metrics.result_tasks.month,metrics.result_tasks.week,'按款式去重；包括生成和微调','✧')}
      ${metric('归档的灵感图片',metrics.archived_images.month,metrics.archived_images.week,'按图片归档时间统计','▧')}
      ${metric('保存的局部素材',metrics.detail_materials.month,metrics.detail_materials.week,'不包含成衣底稿和已删除素材','◇')}
    </div>
    <div class="home-content-grid">
      <section class="home-panel home-results"><div class="home-section-head"><div><h2>最近生成的效果图</h2>
        <p>每个款式展示最新一版，可返回工作台继续调整</p></div>
        <button class="home-link" data-page="workbench">查看工作台 →</button></div>
        <div class="home-work-grid">${resultCards(home.recent_results)}</div></section>
      <section class="home-panel home-rhythm"><h2>这一周的创作节奏</h2>
        <p>记录真实操作，不设打卡压力</p>
        <div class="home-rhythm-emphasis"><span>本周已有</span><strong>${home.active_days} 天在创作</strong>
          <small>归档图片、保存素材或生成效果图</small></div>
        ${activityChart(home.week_activity)}
        <div class="home-rhythm-note">每天的柱形表示当日记录数；同一款式的多次生成会形成多条记录。</div>
      </section></div>
    <div class="home-bottom">
      <section class="home-panel"><h2>近期工作足迹</h2><p>回看最近保存的成果与灵感</p>
        <div class="home-events">${eventCards(home.recent_events)}</div></section>
      <section class="home-panel"><h2>继续创作</h2><p>从上次停下的地方接着做</p>
        <div class="home-continue">
          ${home.continue_task?`<button data-action="open-task" data-id="${escapeHtml(home.continue_task.task_id)}">继续「${escapeHtml(home.continue_task.name)}」<span>→</span></button>`:
            '<button data-page="workbench">创建第一件款式任务<span>→</span></button>'}
          <button data-page="inbox">查看待处理图片 · ${home.pending_images} 张<span>→</span></button>
        </div></section></div>
    <p class="home-footnote">统计范围为本机当前月份和周一至今日。款式成果依据已保存的效果图版本，不代表人工定稿；删除的数据不计入。</p>
  </div>`;
}
