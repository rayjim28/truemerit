/* Run the account controller with simulated requests and browser storage. */
'use strict';
const assert=require('node:assert/strict');
const vm=require('node:vm');
const source=require('node:fs').readFileSync(require('node:path').join(__dirname,'../frontend/static/js/account.js'),'utf8');
function fixture(options={}){
 const config={cart:'{"1":1,"90":4}',items:[{id:1,qty:4},{id:2,qty:1},{id:-1,qty:2}],catalog:[{id:1,stock:3,price_cents:1999},{id:2,stock:0,price_cents:999},{id:-1,stock:5,price_cents:2999}],orderStatus:200,catalogStatus:200,...options};
 const nodes=new Map(),requests=[],writes=[],navigation=[],bagEvents=[],bagOpens=[];let release;
 const pending=new Promise(r=>{release=r;});
 const make=(id,extra={})=>{const node={id,hidden:true,disabled:false,textContent:'Buy again',dataset:{},attributes:{},addEventListener(type,fn){this[type]=fn;},setAttribute(key,value){this.attributes[key]=value;},...extra};nodes.set(id,node);return node;};
 const buttons=[0,1].map(i=>make('buy-'+i,{dataset:{buyAgain:'order-'+i,buyFeedback:'feedback-'+i}}));
 buttons.forEach((b,i)=>make('feedback-'+i,{textContent:''}));
 make('orders-feedback',{textContent:''});
 const logout=make('account-logout',{textContent:'Sign out'});make('logout-feedback',{textContent:''});
 const storage={getItem(){if(config.readFailure)throw Error('Storage blocked');return config.cart;},setItem(key,value){if(config.writeFailure)throw Error('Storage full');writes.push({key,value});config.cart=value;}};
 vm.runInNewContext(source,{document:{getElementById:id=>nodes.get(id)||null,querySelectorAll:selector=>selector==='[data-buy-again]'?buttons:[],dispatchEvent:event=>bagEvents.push(event.type)},URLSearchParams,
  Event:class {constructor(type){this.type=type;}},window:{TrueMeritBag:{open:()=>bagOpens.push('open')}},
  localStorage:storage,location:{search:'',assign:path=>navigation.push(path)},fetch:async(path,args)=>{
   requests.push({path,args});if(config.wait)await pending;if(config.networkFailure)throw Error('Simulated offline');
   const status=path==='/api/account/logout'?(config.logoutStatus||200):path==='/api/products'?config.catalogStatus:config.orderStatus;
   return {status,ok:status<400,json:async()=>{if(config.badJSON)throw Error('Parser internals should not be shown');return path==='/api/products'?config.catalog:{items:config.items};}};
  }});
 return {config,buttons,logout,nodes,requests,writes,navigation,bagEvents,bagOpens,release,status:i=>nodes.get('feedback-'+i)};
}
(async()=>{
 const f=fixture({wait:true});assert.equal(f.buttons[0].hidden,false);
 const first=f.buttons[0].click(),duplicate=f.buttons[1].click();
 assert.equal(f.requests.length,2,'Only one reorder may run at a time');assert(f.buttons.every(b=>b.disabled));
 assert.equal(f.buttons[0].attributes['aria-busy'],'true');f.release();await Promise.all([first,duplicate]);
 assert.deepEqual(JSON.parse(f.config.cart),{'1':3,'90':4,'-1':2});assert.deepEqual(f.navigation,[]);assert.deepEqual(f.bagOpens,['open']);assert.deepEqual(f.bagEvents,['truemerit:bag-changed']);
 assert.equal(f.status(0).textContent,'4 items added to your bag.');assert.equal(f.status(0).dataset.state,'success');
 assert(f.requests.every(r=>r.args.credentials==='same-origin'));assert.equal(f.writes.length,1,'Concurrent clicks save only once');assert(f.buttons.every(b=>!b.disabled),'Buttons recover when the in-page bag opens');

 const cap=fixture({cart:'{"1":29}',items:[{id:1,qty:30}],catalog:[{id:1,stock:100,price_cents:1999}]});await cap.buttons[0].click();assert.equal(JSON.parse(cap.config.cart)['1'],30);
 for(const opts of [{items:[{id:2,qty:2}]},{items:[{id:1,qty:1}],cart:'{"1":3,"90":4}'},{catalog:[{id:1,stock:9,price_cents:0},{id:-1,stock:9,price_cents:100,active:false}]}]){
  const unavailable=fixture(opts),before=unavailable.config.cart;await unavailable.buttons[0].click();
  assert.equal(unavailable.writes.length,0);assert.equal(unavailable.config.cart,before);assert.equal(unavailable.navigation.length,0);
  assert.equal(unavailable.status(0).dataset.state,'error');assert.equal(unavailable.buttons[0].disabled,false);
 }
 for(const opts of [{cart:'broken JSON'},{cart:'[]'},{cart:'null'},{readFailure:true},{writeFailure:true},{cart:'{"1":2.5}'}]){
  const blocked=fixture(opts),before=blocked.config.cart;await blocked.buttons[0].click();assert.equal(blocked.config.cart,before);
  assert.equal(blocked.navigation.length,0);assert.equal(blocked.buttons[0].disabled,false);assert.match(blocked.status(0).textContent,/bag/);
 }
 for(const opts of [{orderStatus:401},{orderStatus:404},{catalogStatus:503},{networkFailure:true},{badJSON:true},{catalog:null},{items:null}]){
  const failed=fixture(opts);await failed.buttons[0].click();assert.equal(failed.writes.length,0);assert.equal(failed.navigation.length,0);
  assert.equal(failed.status(0).dataset.state,'error');assert.equal(failed.buttons[0].disabled,false);
  assert.doesNotMatch(failed.status(0).textContent,/Parser internals/);
  if(opts.networkFailure)assert.match(failed.status(0).textContent,/Check your connection and try again/);
 }
 const retry=fixture({orderStatus:503});await retry.buttons[0].click();retry.config.orderStatus=200;await retry.buttons[0].click();assert.deepEqual(retry.navigation,[]);assert.deepEqual(retry.bagOpens,['open']);
 const logout=fixture({logoutStatus:503});await logout.logout.click();assert.equal(logout.logout.disabled,false);assert.match(logout.nodes.get('logout-feedback').textContent,/try again/);
 logout.config.logoutStatus=200;await logout.logout.click();assert.equal(logout.navigation[0],'/account');assert.equal(logout.requests[0].args.method,'POST');
 console.log('Account overview interactions passed: reorder stock, bundles, existing bags, concurrency, session failures, storage errors, retry and sign out.');
})().catch(error=>{console.error(error);process.exitCode=1;});
