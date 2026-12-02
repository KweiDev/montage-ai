import test from 'node:test';
import assert from 'node:assert/strict';
import {homePage} from '../../apps/web/home.js';

const empty={
  month:'2026-12',week_start:'2026-11-30',timezone_offset:'+0800',
  metrics:{result_tasks:{month:0,week:0},archived_images:{month:0,week:0},
    detail_materials:{month:0,week:0}},
  recent_results:[],week_activity:Array.from({length:7},(_,i)=>({
    date:`2026-12-0${i+1}`,events:0})),
  active_days:0,recent_events:[],continue_task:null,pending_images:0
};

test('home displays live zero states without prototype counts or broken cards',()=>{
  const html=homePage(empty);
  assert.match(html,/有新效果图的款式/);
  assert.match(html,/还没有效果图/);
  assert.match(html,/本周还没有新的归档/);
  assert.match(html,/创建第一件款式任务/);
  assert.match(html,/待处理图片 · 0 张/);
  assert.doesNotMatch(html,/原型示意|7 件|26 张|14 个/);
});

test('home escapes stored task and material names and links to existing routes',()=>{
  const data=structuredClone(empty);
  data.metrics.result_tasks={month:1,week:1};
  data.metrics.archived_images={month:2,week:0};
  data.metrics.detail_materials={month:3,week:2};
  data.recent_results=[{task_id:'task-1',task_name:'<img src=x onerror=alert(1)>',
    category:'coat',version_id:'version-1',version_number:2,
    created_at:'2026-12-01T00:00:00Z',
    asset_url:'/api/v1/result-versions/version-1/asset'}];
  data.week_activity[0].events=3;
  data.active_days=1;
  data.recent_events=[{kind:'material',created_at:'2026-12-01T00:00:00Z',
    label:'<script>alert(1)</script>',task_id:null}];
  data.continue_task={task_id:'task-1',name:'继续 <em>款式</em>'};
  const html=homePage(data);
  assert.match(html,/data-asset="\/api\/v1\/result-versions\/version-1\/asset"/);
  assert.match(html,/data-action="open-task" data-id="task-1"/);
  assert.match(html,/&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html,/&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.doesNotMatch(html,/<script>alert\(1\)<\/script>/);
  assert.match(html,/本周 \+2/);
});
