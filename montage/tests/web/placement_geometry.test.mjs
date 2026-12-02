import test from 'node:test';
import assert from 'node:assert/strict';
import {centeredPlacementRect,constrainSymmetricRect,guideContentBox,guideToImageRect,imageToGuideRect,mirrorRect,
  movePlacementRect,resizePlacementRect} from '../../apps/web/stage2_geometry.js';

test('new detail starts visibly in the middle of the garment canvas',()=>{
  const rect=centeredPlacementRect();
  assert.equal(rect.x+rect.w/2,.5);
  assert.equal(rect.y+rect.h/2,.5);
  assert.ok(rect.w>=.2&&rect.h>=.2);
});

test('moving and resizing keep the chosen coordinates within the canvas',()=>{
  const initial=centeredPlacementRect();
  for(const [actual,expected] of [
    [movePlacementRect(initial,.15,-.1),{x:.55,y:.3,w:.2,h:.2}],
    [resizePlacementRect(initial,.1,.05),{x:.4,y:.4,w:.3,h:.25}],
    [movePlacementRect(initial,2,2),{x:.8,y:.8,w:.2,h:.2}],
  ])for(const key of Object.keys(expected))assert.ok(Math.abs(actual[key]-expected[key])<1e-12,key);
});

test('paired details remain mirrored after movement',()=>{
  const right=constrainSymmetricRect(movePlacementRect(centeredPlacementRect(),.12,.04),'right');
  const left=mirrorRect(right);
  assert.ok(right.x>=.5);
  assert.ok(left.x+left.w<=.5);
  assert.equal(left.y,right.y);
});

test('portrait garment drag coordinates map back to the square AI guide',()=>{
  const box=guideContentBox(720,960);
  const first=guideToImageRect(centeredPlacementRect(),box);
  assert.ok(first.x>0&&first.y>0&&first.x+first.w<1&&first.y+first.h<1);
  const moved=movePlacementRect(first,.1,.05);
  const saved=imageToGuideRect(moved,box);
  const reloaded=guideToImageRect(saved,box);
  for(const key of ['x','y','w','h'])assert.ok(Math.abs(reloaded[key]-moved[key])<1e-12,key);
  assert.ok(Math.abs(saved.x-centeredPlacementRect().x-.1*box.w)<1e-12);
  assert.ok(Math.abs(saved.y-centeredPlacementRect().y-.05*box.h)<1e-12);
});
