let token = null;
let bootstrapNonce = null;
let renewal = null;
const cache = new Map();

async function renewSession() {
  if (!bootstrapNonce) throw new Error('本地会话已失效，请从 Montage 启动器重新打开应用。');
  if (!renewal) renewal=(async()=>{
    const response = await fetch('/api/v1/session', {method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({bootstrap_nonce:bootstrapNonce})});
    if (!response.ok) throw new Error('本地会话已失效，请从 Montage 启动器重新打开应用。');
    token=(await response.json()).token;
    sessionStorage.setItem('montage-session',token);
  })().finally(()=>{renewal=null;});
  return renewal;
}

export async function startSession() {
  const nonce = new URLSearchParams(location.hash.slice(1)).get('bootstrap');
  history.replaceState(null, '', location.pathname);
  if (nonce) sessionStorage.setItem('montage-bootstrap',nonce);
  bootstrapNonce=nonce||sessionStorage.getItem('montage-bootstrap');
  if (bootstrapNonce) await renewSession();
  else {
    token=sessionStorage.getItem('montage-session');
    if (!token) throw new Error('请从 Montage 启动器打开。');
  }
}

async function authorizedFetch(path,init={}) {
  const sentToken=token;
  const request=()=>fetch(path,{...init,headers:{...init.headers,'Authorization':`Bearer ${token}`}});
  let response=await request();
  if (response.status===401) {
    if (sentToken===token) await renewSession();
    response=await request();
  }
  return response;
}

export async function api(path, method='GET', body=null, revision=null, idempotencyKey=null) {
  const headers = {};
  if (method === 'POST' && path==='/api/v1/generation-jobs')
    headers['Idempotency-Key'] = idempotencyKey || crypto.randomUUID();
  if (revision !== null) headers['If-Match'] = String(revision);
  if (body !== null && !(body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await authorizedFetch(path, {method, headers,
    body:body === null ? undefined : body instanceof FormData ? body : JSON.stringify(body)});
  if (!response.ok) {
    const problem = await response.json().catch(()=>({}));
    const detail=problem.detail||problem;
    throw new Error(detail.message || detail.code || `请求失败：${response.status}`);
  }
  if (response.status === 204) return null;
  return response.json();
}

export async function asset(path) {
  if (cache.has(path)) return cache.get(path);
  const response = await authorizedFetch(path);
  if (!response.ok) throw new Error(`图片读取失败：${response.status}`);
  const url = URL.createObjectURL(await response.blob()); cache.set(path,url);
  return url;
}

export async function previewRegion(imageId, rect) {
  const response=await authorizedFetch(`/api/v1/images/${imageId}/region-preview`,{
    method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(rect)});
  if(!response.ok){const problem=await response.json().catch(()=>({}));
    throw new Error(problem.message||problem.code||`裁图核对失败：${response.status}`);}
  return URL.createObjectURL(await response.blob());
}

export function clearAssets() { for (const url of cache.values()) URL.revokeObjectURL(url); cache.clear(); }

export async function download(path, filename) {
  const response = await authorizedFetch(path);
  if (!response.ok) throw new Error(`下载失败：${response.status}`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a'); link.href=url; link.download=filename; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
