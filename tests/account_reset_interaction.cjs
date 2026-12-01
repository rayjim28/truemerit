'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../frontend/static/js/reset.js'), 'utf8');
function fixture(hash = '#token=sample-reset-value', status = 200, options = {}) {
  const nodes = new Map(), requests = [], history = [];
  const make = id => {
    const node = {id, hidden:true, disabled:true, value:'', type:'password', textContent:'', dataset:{}, attributes:{},
      addEventListener(type, fn){this[type]=fn;}, setAttribute(key,value){this.attributes[key]=value;}, focus(){this.focused=true;}};
    nodes.set(id,node); return node;
  };
  for(const id of ['reset-form','reset-fields','reset-pass','reset-confirm','reset-submit','reset-submit-label','reset-visibility','reset-feedback','reset-pass-error','reset-confirm-error','reset-unavailable','reset-unavailable-copy','reset-unavailable-title','reset-success','reset-success-title']) make(id);
  let release;
  const pending = new Promise(resolve=>{release=resolve;});
  vm.runInNewContext(source, {document:{getElementById:id=>nodes.get(id)}, URLSearchParams,
    location:{hash,pathname:'/account/reset'}, history:{replaceState(...args){history.push(args);}},
    fetch:async(path,args)=>{requests.push({path,args});await pending;if(options.offline)throw Error('Internal network error');return {status,ok:status<400,json:async()=>({ok:status<400})};}});
  const get=id=>nodes.get(id);
  return {get,requests,history,release,submit:()=>get('reset-form').submit({preventDefault(){}})};
}
(async()=>{
  const missing=fixture('');
  assert.equal(missing.get('reset-form').hidden,true);
  assert.equal(missing.get('reset-unavailable').hidden,false);
  assert.equal(missing.get('reset-unavailable-title').focused,true);
  assert.deepEqual(missing.history,[[null,'','/account/reset']]);
  const f=fixture();
  assert.equal(f.get('reset-form').hidden,false);
  assert.equal(f.get('reset-fields').disabled,false);
  await f.submit();assert.equal(f.requests.length,0);
  assert.match(f.get('reset-pass-error').textContent,/12/);
  f.get('reset-pass').value='new-test-password';f.get('reset-confirm').value='not-matching';
  await f.submit();assert.equal(f.requests.length,0);
  assert.match(f.get('reset-confirm-error').textContent,/match/);
  f.get('reset-confirm').value='new-test-password';
  f.get('reset-visibility').click();assert.equal(f.get('reset-pass').type,'text');assert.equal(f.get('reset-confirm').type,'text');
  const save=f.submit();await f.submit();assert.equal(f.requests.length,1);
  assert.equal(f.get('reset-fields').disabled,true);
  f.release();await save;
  assert.equal(f.requests[0].path,'/api/account/reset-password');
  assert.deepEqual(JSON.parse(f.requests[0].args.body),{token:'sample-reset-value',new_password:'new-test-password'});
  assert.equal(f.get('reset-success').hidden,false);
  assert.equal(f.get('reset-success-title').focused,true);
  assert.equal(f.get('reset-pass').value,'');
  assert.equal(f.get('reset-confirm').value,'');
  await f.submit();assert.equal(f.requests.length,1);
  for(const status of [400,429,503]){
    const failed=fixture('#token=sample-reset-value',status);
    failed.get('reset-pass').value=failed.get('reset-confirm').value='new-test-password';
    failed.release();await failed.submit();
    if(status===400){assert.equal(failed.get('reset-unavailable').hidden,false);assert.equal(failed.get('reset-form').hidden,true);}
    else {assert.equal(failed.get('reset-fields').disabled,false);assert.equal(failed.get('reset-feedback').dataset.state,'error');}
  }
  const offline=fixture('#token=sample-reset-value',200,{offline:true});
  offline.get('reset-pass').value=offline.get('reset-confirm').value='new-test-password';offline.release();await offline.submit();
  assert.equal(offline.get('reset-fields').disabled,false);
  assert.match(offline.get('reset-feedback').textContent,/could not confirm/);
  console.log('Password reset interactions passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
