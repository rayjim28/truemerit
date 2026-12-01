'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../frontend/static/js/account.js'), 'utf8');

function fixture(search = '', status = 200) {
  const nodes = new Map(), requests = [], navigation = [];
  const make = (id, extra = {}) => {
    const node = {id, hidden:false, disabled:false, value:'', textContent:'', dataset:{}, attributes:{},
      classList:{toggle(){}}, validity:{typeMismatch:false},
      addEventListener(type, fn){this[type]=fn;}, setAttribute(key,value){this.attributes[key]=value;},
      focus(){this.focused=true;}, ...extra};
    nodes.set(id,node); return node;
  };
  const button=make('submit'), registerButton=make('register-submit');
  const email=make('login-email'), password=make('login-password',{type:'password'});
  const signin=make('customer-signin',{querySelector:()=>button});
  const register=make('customer-register',{hidden:true,querySelector:()=>registerButton});
  for (const id of ['login-email-error','login-password-error','login-visibility','login-submit-label','login-checkout-note','account-feedback','tab-signin','tab-register','forgot-open','forgot-back','forgot-email','register-confirm']) make(id);
  make('forgot-form',{hidden:true,querySelector:()=>button});
  class FormData { entries(){return [['email',email.value],['password',password.value]];} }
  let release;
  const pending=new Promise(resolve=>{release=resolve;});
  vm.runInNewContext(source,{document:{getElementById:id=>nodes.get(id)||null,querySelectorAll:()=>[]},
    URLSearchParams,FormData,location:{search,assign:path=>navigation.push(path)},
    fetch:async(path,args)=>{requests.push({path,args});await pending;return {ok:status<400,status,json:async()=>({detail:'Internal detail'})};}});
  return {nodes,requests,navigation,email,password,signin,register,button,release,submit:()=>signin.submit({preventDefault(){}})};
}
(async()=>{
  const f=fixture('?next=checkout');
  assert.equal(f.nodes.get('login-checkout-note').hidden,false);
  assert.match(f.nodes.get('login-submit-label').textContent,/checkout/);
  await f.submit();
  assert.equal(f.requests.length,0);
  assert.equal(f.email.attributes['aria-invalid'],'true');
  assert.equal(f.password.attributes['aria-invalid'],'true');
  assert.equal(f.email.focused,true);
  f.email.value='customer@example.com';f.email.input();f.password.value='valid-password';f.password.input();
  f.nodes.get('login-visibility').click();assert.equal(f.password.type,'text');
  f.nodes.get('login-visibility').click();assert.equal(f.password.type,'password');
  f.nodes.get('forgot-open').click();assert.equal(f.signin.hidden,true);
  f.nodes.get('tab-register').click();assert.equal(f.nodes.get('forgot-form').hidden,true);assert.equal(f.register.hidden,false);
  f.nodes.get('tab-signin').click();
  const first=f.submit();await f.submit();
  assert.equal(f.requests.length,1);assert.equal(f.button.disabled,true);
  f.release();await first;
  assert.deepEqual(f.navigation,['/checkout']);
  assert.equal(f.requests[0].path,'/api/account/login');
  const denied=fixture('?next=https://example.com',401);
  denied.email.value='customer@example.com';denied.password.value='wrong';
  denied.release();await denied.submit();
  assert.equal(denied.button.disabled,false);assert.equal(denied.navigation.length,0);
  assert.match(denied.nodes.get('account-feedback').textContent,/Check your email and password/);
  assert.equal(denied.nodes.get('account-feedback').dataset.state,'error');
  const normal=fixture('?next=https://example.com');normal.email.value='customer@example.com';normal.password.value='valid-password';normal.release();await normal.submit();assert.deepEqual(normal.navigation,['/account']);
  console.log('Account sign-in interactions passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
