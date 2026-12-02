import test from 'node:test';
import assert from 'node:assert/strict';
import {fitImageSize,previewCanvasSize,rectFromPointer,styleRect} from '../../apps/web/stage2_geometry.js';

test('the annotation layer keeps the image aspect ratio at every zoom',()=>{
  for(const zoom of [.5,1,2]){
    const size=fitImageSize(1200,1732,760,650,zoom);
    assert.ok(Math.abs(size.width/size.height-1200/1732)<1e-12);
    assert.ok(size.width<=740*zoom+1e-9);
    assert.ok(size.height<=630*zoom+1e-9);
  }
});

test('a drag selects the same source pixels after centering, scrolling and zooming',()=>{
  const expected={x:.31,y:.19,w:.27,h:.42};
  for(const zoom of [.5,1,2]){
    const size=fitImageSize(1200,1732,760,650,zoom);
    const surface={left:120+zoom*37,top:90-zoom*14,...size};
    const start={x:surface.left+expected.x*size.width,y:surface.top+expected.y*size.height};
    const end={x:start.x+expected.w*size.width,y:start.y+expected.h*size.height};
    const actual=rectFromPointer(start,end,surface);
    for(const key of Object.keys(expected))assert.ok(Math.abs(actual[key]-expected[key])<1e-12,key);
    assert.equal(Math.floor(actual.x*1200),372);
    assert.equal(Math.floor(actual.y*1732),329);
    const displayed=Object.fromEntries([...styleRect(actual).matchAll(/(left|top|width|height):([\d.]+)%/g)]
      .map(([,key,value])=>[key,Number(value)]));
    for(const [key,value] of Object.entries({left:31,top:19,width:27,height:42}))
      assert.ok(Math.abs(displayed[key]-value)<1e-9,key);
  }
});

test('drag endpoints outside the displayed image stay inside the source image',()=>{
  const surface={left:300,top:200,width:240,height:346.4};
  assert.deepEqual(rectFromPointer({x:250,y:150},{x:580,y:600},surface),{x:0,y:0,w:1,h:1});
});

test('live crop preview stays small for a high resolution source',()=>{
  assert.deepEqual(previewCanvasSize(6000,4000),{width:420,height:280});
  assert.deepEqual(previewCanvasSize(200,100),{width:200,height:100});
});
