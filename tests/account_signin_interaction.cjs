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
  const registerName=make('register-name'), registerEmail=make('register-email'), registerPassword=make('register-password',{type:'password'}), registerConfirm=make('register-confirm',{type:'password'});
  for (const id of ['register-name-error','register-email-error','register-password-error','register-confirm-error','register-visibility','register-submit-label','register-checkout-note']) make(id);
  const signin=make('customer-signin',{querySelector:()=>button});
  const register=make('customer-register',{hidden:true,querySelector:()=>registerButton});
  for (const id of ['login-email-error','login-password-error','login-visibility','login-submit-label','login-checkout-note','account-feedback','tab-signin','tab-register','forgot-open','forgot-back','forgot-email']) make(id);
  make('forgot-form',{hidden:true,querySelector:()=>button});
  class FormData { constructor(form){this.form=form;} entries(){return this.form===register?[['full_name',registerName.value],['email',registerEmail.value],['password',registerPassword.value]]:[['email',email.value],['password',password.value]];} }
  let release;
  const pending=new Promise(resolve=>{release=resolve;});
  vm.runInNewContext(source,{document:{getElementById:id=>nodes.get(id)||null,querySelectorAll:()=>[]},
    URLSearchParams,FormData,location:{search,assign:path=>navigation.push(path)},
    fetch:async(path,args)=>{requests.push({path,args});await pending;return {ok:status<400,status,json:async()=>({detail:'Internal detail'})};}});
  return {nodes,requests,navigation,email,password,signin,register,button,registerButton,registerName,registerEmail,registerPassword,registerConfirm,release,registerSubmit:()=>register.submit({preventDefault(){}}),submit:()=>signin.submit({preventDefault(){}})};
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
  const signup=fixture('?mode=register&next=checkout');
  assert.equal(signup.register.hidden,false);
  assert.equal(signup.nodes.get('register-checkout-note').hidden,false);
  await signup.registerSubmit();assert.equal(signup.requests.length,0);
  assert.equal(signup.registerName.focused,true);
  signup.registerName.value='  Test Shopper  ';signup.registerEmail.value='shopper@example.com';
  signup.registerPassword.value='short';signup.registerConfirm.value='different';
  await signup.registerSubmit();assert.equal(signup.requests.length,0);
  assert.match(signup.nodes.get('register-password-error').textContent,/12/);
  assert.match(signup.nodes.get('register-confirm-error').textContent,/match/);
  signup.registerPassword.value='valid-password-123';signup.registerConfirm.value='valid-password-123';
  signup.nodes.get('register-visibility').click();assert.equal(signup.registerPassword.type,'text');assert.equal(signup.registerConfirm.type,'text');
  signup.nodes.get('register-visibility').click();assert.equal(signup.registerConfirm.type,'password');
  const create=signup.registerSubmit();await signup.registerSubmit();assert.equal(signup.requests.length,1);assert.equal(signup.registerButton.disabled,true);
  signup.release();await create;assert.deepEqual(signup.navigation,['/checkout']);
  assert.equal(signup.requests[0].path,'/api/account/register');
  assert.deepEqual(JSON.parse(signup.requests[0].args.body),{full_name:'Test Shopper',email:'shopper@example.com',password:'valid-password-123'});
  for(const status of [409,429,503]){
    const failed=fixture('?mode=register',status);failed.registerName.value='Test Shopper';failed.registerEmail.value='shopper@example.com';failed.registerPassword.value=failed.registerConfirm.value='valid-password-123';
    failed.release();await failed.registerSubmit();assert.equal(failed.registerButton.disabled,false);assert.equal(failed.navigation.length,0);
    assert.equal(failed.nodes.get('account-feedback').dataset.state,'error');
    assert.equal(failed.nodes.get('register-submit-label').textContent,'Create account');
    if(status===409)assert.match(failed.nodes.get('account-feedback').textContent,/already exists/);
  }
  console.log('Account sign-in and registration interactions passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
