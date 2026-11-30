/* Exercise security controls with fake credentials and simulated requests. */
'use strict';
const assert=require('node:assert/strict');
const vm=require('node:vm');
const source=require('node:fs').readFileSync(require('node:path').join(__dirname,'../frontend/static/js/account-security.js'),'utf8');
function fixture(options={}){
 const config={status:200,ok:true,detail:'',...options},nodes=new Map(),requests=[];let focus,release;
 const pending=new Promise(resolve=>{release=resolve;});
 const node=id=>{
  if(config.verified&&['resend-verification','verification-feedback'].includes(id))return null;
  if(!nodes.has(id))nodes.set(id,{id,value:'',type:'password',hidden:false,disabled:false,textContent:'',dataset:{},attrs:{},custom:'',
   setCustomValidity(text){this.custom=text;},get validity(){return {valid:!this.custom&&(!(this.id.startsWith('security-'))||!!this.value)};},
   get effectivelyDisabled(){return this.disabled||(this.id.startsWith('security-')&&nodes.get('password-fields')?.disabled);},
   get validationMessage(){return this.effectivelyDisabled?'':this.custom||'Please fill out this field.';},setAttribute(name,value){this.attrs[name]=value;},hasAttribute(name){return name in this.attrs;},
   addEventListener(type,fn){this[type]=fn;},focus(){if(!this.effectivelyDisabled)focus=this.id;}});
  return nodes.get(id);
 };
 const inputs=['security-current-password','security-new-password','security-confirm-password'].map(node);
 inputs[0].value='  SampleCurrentPassword123!  ';inputs[1].value=inputs[2].value='  SampleNewPassword123!  ';
 node('password-result').hidden=true;node('password-recovery-signin').hidden=true;
 node('change-password').checkValidity=()=>inputs.every(input=>input.validity.valid);
 vm.runInNewContext(source,{document:{getElementById:node},fetch:async(path,args)=>{
  requests.push({path,args,payload:args.body?JSON.parse(args.body):undefined});if(config.wait)await pending;
  if(config.network)throw Error('Fake network failure');return {status:config.status,ok:config.status<400,json:async()=>{if(config.badJSON)throw Error('Fake invalid JSON');return {ok:config.ok,detail:config.detail};}};
 }});
 return {config,node,inputs,requests,release,focus:()=>focus,send:()=>node('change-password').submit({preventDefault(){}}),input:field=>node('change-password').input({target:field}),verify:()=>node('resend-verification').click()};
}
(async()=>{
 const empty=fixture();empty.inputs.forEach(f=>{f.value='';});await empty.send();assert.equal(empty.requests.length,0);assert.equal(empty.focus(),'security-current-password');
 assert.match(empty.node('new-password-error').textContent,/12–128/);
 const bad=fixture();bad.inputs[1].value='short';bad.inputs[2].value='different';await bad.send();assert.equal(bad.requests.length,0);assert.match(bad.node('confirm-password-error').textContent,/do not match/);
 const unicode=fixture();unicode.inputs[1].value=unicode.inputs[2].value='😀'.repeat(6);await unicode.send();assert.equal(unicode.requests.length,0,'Use the server character count, not UTF-16 length');
 const visible=fixture();visible.node('password-visibility').click();assert(visible.inputs.every(f=>f.type==='text'));assert.equal(visible.node('password-visibility').attrs['aria-pressed'],'true');visible.node('password-visibility').click();assert(visible.inputs.every(f=>f.type==='password'));

 const success=fixture({wait:true}),payload={current_password:success.inputs[0].value,new_password:success.inputs[1].value};
 const first=success.send(),second=success.send(),verifyWhileBusy=success.verify();assert.equal(success.requests.length,1);assert(success.node('password-fields').disabled);success.release();await Promise.all([first,second,verifyWhileBusy]);
 assert.deepEqual(success.requests[0].payload,payload,'Do not trim passwords or send the confirmation field');assert.equal(success.requests[0].args.credentials,'same-origin');
 assert.equal(success.node('password-result-title').textContent,'Password updated.');assert.match(success.node('password-result-copy').textContent,/all devices/);
 assert(success.inputs.every(f=>f.value===''&&f.type==='password'));assert(success.node('change-password').hidden);assert(success.node('password-submit').disabled);assert.equal(success.focus(),'password-result-title');await success.send();assert.equal(success.requests.length,1);

 const wrong=fixture({status:401,detail:'Current password is incorrect.'});await wrong.send();assert.equal(wrong.focus(),'security-current-password');assert.equal(wrong.node('password-result').hidden,true);assert.equal(wrong.node('password-fields').disabled,false);
 assert.match(wrong.node('current-password-error').textContent,/current password doesn’t match/);assert.equal(wrong.inputs[0].attrs['aria-invalid'],'true');
 wrong.config.status=200;wrong.config.detail='';wrong.inputs[0].value='SampleCorrectCurrent123!';wrong.input(wrong.inputs[0]);await wrong.send();assert.equal(wrong.node('password-result-title').textContent,'Password updated.');
 const expired=fixture({status:401,detail:'Sign in first.'});await expired.send();assert.equal(expired.node('password-result-title').textContent,'Sign in to continue.');assert(expired.inputs.every(f=>f.value===''));assert(expired.node('password-fields').disabled);
 for(const status of [403,422,429]){const f=fixture({status});await f.send();assert.equal(f.node('password-result').hidden,true);assert.equal(f.node('password-fields').disabled,false);assert(f.inputs[1].value);assert.equal(f.node('password-feedback').dataset.state,'error');}
 for(const options of [{status:503},{network:true},{badJSON:true},{ok:false}]){const f=fixture(options);await f.send();assert.equal(f.node('password-result').hidden,true);assert.equal(f.node('password-recovery-signin').hidden,false);assert.match(f.node('password-feedback').textContent,/couldn’t confirm/);assert.equal(f.node('password-submit').disabled,false);}

 const verification=fixture({wait:true});const sent=verification.verify(),duplicate=verification.verify(),passwordWhileBusy=verification.send();assert.equal(verification.requests.length,1);verification.release();await Promise.all([sent,duplicate,passwordWhileBusy]);
 assert.equal(verification.requests[0].path,'/api/account/resend-verification');assert.equal(verification.requests[0].args.method,'POST');assert.equal(verification.node('verification-feedback').dataset.state,'success');assert(verification.node('resend-verification').disabled);assert(!verification.node('password-fields').disabled);await verification.verify();assert.equal(verification.requests.length,1);
 for(const options of [{status:403},{status:429},{status:503},{network:true},{badJSON:true}]){const f=fixture(options);await f.verify();assert.equal(f.node('resend-verification').disabled,false);assert.equal(f.node('verification-feedback').dataset.state,'error');}
 const retry=fixture({status:503});await retry.verify();retry.config.status=200;await retry.verify();assert.equal(retry.node('verification-feedback').dataset.state,'success');
 const emailExpired=fixture({status:401});await emailExpired.verify();assert.equal(emailExpired.node('password-result-title').textContent,'Sign in to continue.');assert(emailExpired.inputs.every(f=>f.value===''));
 const verified=fixture({verified:true});await verified.send();assert.equal(verified.node('password-result-title').textContent,'Password updated.');
 vm.runInNewContext(source,{document:{getElementById:()=>null}});
 console.log('Account security interactions passed: validation, matching, visibility, request locking, cleared credentials, session recovery, verification and retry.');
})().catch(error=>{console.error(error);process.exitCode=1;});
