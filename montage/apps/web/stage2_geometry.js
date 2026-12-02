export function clamp(value,min,max) { return Math.min(max,Math.max(min,value)); }
export function fitImageSize(imageWidth,imageHeight,stageWidth,stageHeight,zoom=1,padding=20) {
  if (![imageWidth,imageHeight,stageWidth,stageHeight,zoom].every(v=>Number.isFinite(v)&&v>0))
    throw new Error('INVALID_IMAGE_GEOMETRY');
  const fit=Math.min(Math.max(1,stageWidth-padding)/imageWidth,
    Math.max(1,stageHeight-padding)/imageHeight);
  return {width:imageWidth*fit*zoom,height:imageHeight*fit*zoom};
}
export function previewCanvasSize(width,height,maxEdge=420) {
  const scale=Math.min(1,maxEdge/Math.max(width,height));
  return {width:Math.max(1,Math.round(width*scale)),height:Math.max(1,Math.round(height*scale))};
}
export function rectFromPointer(start,end,box) {
  const x1=clamp((start.x-box.left)/box.width,0,1), y1=clamp((start.y-box.top)/box.height,0,1);
  const x2=clamp((end.x-box.left)/box.width,0,1), y2=clamp((end.y-box.top)/box.height,0,1);
  return {x:Math.min(x1,x2),y:Math.min(y1,y2),w:Math.abs(x2-x1),h:Math.abs(y2-y1)};
}
export function styleRect(rect) { return `left:${rect.x*100}%;top:${rect.y*100}%;width:${rect.w*100}%;height:${rect.h*100}%`; }
// The AI guide centers the base inside a 1024-square page (940x900 maximum).
// Workbench interaction uses the visible base image instead of that page's margins.
export function guideContentBox(width,height) {
  const scale=Math.min(1,940/width,900/height);
  const w=width*scale,h=height*scale;
  return {x:(1024-w)/2048,y:(1024-h)/2048,w:w/1024,h:h/1024};
}
export function guideToImageRect(rect,box) {
  const w=clamp(rect.w/box.w,.02,1),h=clamp(rect.h/box.h,.02,1);
  return {x:clamp((rect.x-box.x)/box.w,0,1-w),y:clamp((rect.y-box.y)/box.h,0,1-h),w,h};
}
export function imageToGuideRect(rect,box) {
  return {x:box.x+rect.x*box.w,y:box.y+rect.y*box.h,w:rect.w*box.w,h:rect.h*box.h};
}
export function centeredPlacementRect() { return {x:.4,y:.4,w:.2,h:.2}; }
export function movePlacementRect(rect,dx,dy) {
  return {...rect,x:clamp(rect.x+dx,0,1-rect.w),y:clamp(rect.y+dy,0,1-rect.h)};
}
export function resizePlacementRect(rect,dx,dy) {
  return {...rect,w:clamp(rect.w+dx,.02,1-rect.x),h:clamp(rect.h+dy,.02,1-rect.y)};
}
export function mirrorRect(rect) { return {...rect,x:Number((1-rect.x-rect.w).toFixed(9))}; }
export function constrainSymmetricRect(rect,side) {
  const w=clamp(rect.w,.02,.5);
  return {...rect,w,x:side==='left'?clamp(rect.x,0,.5-w):clamp(rect.x,.5,1-w)};
}
