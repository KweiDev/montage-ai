import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright-core';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const css=fs.readFileSync(path.join(root,'apps/web/stage2.css'),'utf8');
const edge=['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
            'C:/Program Files/Microsoft/Edge/Application/msedge.exe'].find(fs.existsSync);

test('inbox cards align covers, card edges, and actions for mixed content',
  {skip:!edge&&'Edge is unavailable'},async t=>{
    let browser;
    try{browser=await chromium.launch({executablePath:edge,headless:true});}
    catch{t.skip('Edge cannot start in this test environment');return;}
    try{
      for(const width of [360,760,1200]){
        const page=await browser.newPage({viewport:{width,height:900}});
        const titles=['TOP1','QIEGAO 小个子切糕自制秋冬季上衣女新款毛衣外套长袖针织衫',
          '未命名商品','一二良品小个子长标题用于检查卡片对齐与显示边界'];
        await page.setContent(`<style>${css}</style><div class="grid inbox-grid">${titles.map((title,i)=>
          `<article class="card inbox-product"><div class="inbox-cover"><img alt="封面"><span class="inbox-count">${i+1} 张</span></div><strong>${title}</strong><small>${i?'很长的店铺名称 · 7 张待处理 · 部分图片未取得':'本地上传 · 已归档'}</small><div class="toolbar"><button class="button">下载首张图</button><button class="button primary">查看并标注</button></div></article>`).join('')}</div>`);
        const boxes=await page.locator('.inbox-product').evaluateAll(cards=>cards.map(card=>{
          const rect=card.getBoundingClientRect();
          const cover=card.querySelector('.inbox-cover').getBoundingClientRect();
          const actions=card.querySelector('.toolbar').getBoundingClientRect();
          return {height:rect.height,coverHeight:cover.height,coverTop:cover.top-rect.top,
            actionsTop:actions.top-rect.top,overflow:card.scrollHeight>card.clientHeight};
        }));
        assert.equal(new Set(boxes.map(box=>box.height)).size,1,`card height at ${width}px`);
        assert.equal(new Set(boxes.map(box=>box.coverHeight)).size,1,`cover height at ${width}px`);
        assert.equal(new Set(boxes.map(box=>box.coverTop)).size,1,`cover top at ${width}px`);
        assert.equal(new Set(boxes.map(box=>box.actionsTop)).size,1,`actions at ${width}px`);
        assert.ok(boxes.every(box=>!box.overflow),`content overflow at ${width}px`);
        await page.close();
      }
    }finally{await browser.close();}
  });
