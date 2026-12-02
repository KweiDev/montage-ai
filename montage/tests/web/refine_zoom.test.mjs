import test from 'node:test';
import assert from 'node:assert/strict';
import {rectFromPointer,styleRect} from '../../apps/web/stage2_geometry.js';
import {setGenerationResultZoom} from '../../apps/web/stage4_generation.js';

test('refine boxes retain image-relative coordinates across zoom levels',()=>{
  const atOne=rectFromPointer({x:120,y:80},{x:420,y:230},
    {left:20,top:30,width:1000,height:500});
  const atThree=rectFromPointer({x:320,y:180},{x:1220,y:630},
    {left:20,top:30,width:3000,height:1500});
  assert.deepEqual(atThree,atOne);
  assert.equal(styleRect(atThree),styleRect(atOne));
  assert.ok(Math.abs(atOne.x-.1)<1e-9&&Math.abs(atOne.w-.3)<1e-9);
});

test('result image fills a wide preview window before zooming',()=>{
  const previous=globalThis.document;
  const viewport={clientWidth:1200,clientHeight:600,scrollLeft:0,scrollTop:0};
  const stage={style:{width:''},get offsetWidth(){return Number.parseFloat(this.style.width)||1180;},
    get offsetHeight(){return this.offsetWidth/2;}};
  const label={textContent:''};
  globalThis.document={getElementById:id=>({
    'result-viewport':viewport,'refine-stage':stage,'result-zoom-value':label})[id]||null};
  try{
    setGenerationResultZoom(1);
    assert.equal(stage.style.width,'1180px');
    setGenerationResultZoom(1.6);
    assert.equal(stage.style.width,'1888px');
    assert.equal(label.textContent,'160%');
  }finally{globalThis.document=previous;}
});
