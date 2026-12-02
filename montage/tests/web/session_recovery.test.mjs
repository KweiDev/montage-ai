import test from 'node:test';
import assert from 'node:assert/strict';

test('expired local session renews and retries the clicked action',async()=>{
  const saved=new Map();
  globalThis.location={hash:'#bootstrap=launch-secret',pathname:'/'};
  globalThis.history={replaceState(){globalThis.location.hash='';}};
  globalThis.sessionStorage={getItem:key=>saved.get(key)||null,setItem:(key,value)=>saved.set(key,value)};
  let issues=0,actions=0;
  globalThis.fetch=async(path,options={})=>{
    if(path==='/api/v1/session')return {ok:true,status:201,json:async()=>({token:`token-${++issues}`})};
    if(path==='/api/v1/generation-jobs'){
      actions++;
      if(options.headers.Authorization==='Bearer token-1')
        return {ok:false,status:401,json:async()=>({code:'AUTH_REQUIRED'})};
      assert.equal(options.headers.Authorization,'Bearer token-2');
      return {ok:true,status:200,json:async()=>({job_id:'job-1'})};
    }
    throw new Error(`unexpected path ${path}`);
  };
  const {startSession,api}=await import('../../apps/web/stage2_api.js');
  await startSession();
  assert.deepEqual(await api('/api/v1/generation-jobs','POST'),{job_id:'job-1'});
  assert.equal(issues,2);
  assert.equal(actions,2);
  assert.equal(saved.get('montage-bootstrap'),'launch-secret');
});

