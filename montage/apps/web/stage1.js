let sessionToken = null;
const statusNode = document.getElementById('status');
const imagesNode = document.getElementById('images');
const countNode = document.getElementById('count');
const objectUrls = [];
function status(text) { statusNode.textContent = text; }
async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set('Authorization', `Bearer ${sessionToken}`);
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) throw new Error(`请求失败：${response.status}`);
  return response;
}
async function renderImages() {
  objectUrls.forEach(URL.revokeObjectURL); objectUrls.length = 0;
  imagesNode.replaceChildren();
  const images = await (await api('/api/v1/inbox/images')).json();
  countNode.textContent = `${images.length} 张`;
  for (const item of images) {
    const card = document.createElement('article'); card.className = 'card';
    const img = document.createElement('img'); img.alt = `本地图片 ${item.image_id}`;
    const blob = await (await api(item.asset_url)).blob();
    const imageUrl = URL.createObjectURL(blob); objectUrls.push(imageUrl); img.src = imageUrl;
    const caption = document.createElement('p'); caption.textContent = `${item.width} × ${item.height}`;
    const button = document.createElement('button'); button.textContent = '下载原图';
    button.addEventListener('click', async () => {
      try {
        const result = await api(`/api/v1/images/${item.image_id}/download`);
        const url = URL.createObjectURL(await result.blob()); objectUrls.push(url);
        const a = document.createElement('a'); a.href = url;
        a.download = `montage-${item.image_id}`; a.click(); status('原图已下载。');
      } catch (error) { status(error.message); }
    });
    card.append(img, caption, button); imagesNode.append(card);
  }
}
async function start() {
  const nonce = new URLSearchParams(location.hash.slice(1)).get('bootstrap');
  history.replaceState(null, '', location.pathname);
  if (!nonce) { status('请从 Montage 启动器打开此页面。'); return; }
  try {
    const response = await fetch('/api/v1/session', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ bootstrap_nonce: nonce }) });
    if (!response.ok) throw new Error('本地会话建立失败。');
    sessionToken = (await response.json()).token;
    await renderImages(); status('本地数据已就绪。');
  } catch (error) { status(error.message); }
}
document.getElementById('upload').addEventListener('change', async event => {
  if (!sessionToken || !event.target.files.length) return;
  const form = new FormData(); form.append('file', event.target.files[0]);
  try { status('正在保存图片…'); await api('/api/v1/uploads', { method: 'POST', body: form }); await renderImages(); status('图片已保存在本机。'); }
  catch (error) { status(error.message); }
  event.target.value = '';
});
start();
