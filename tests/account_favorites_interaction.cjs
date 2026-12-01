/* Saved-product requests are simulated; real accounts and bags are untouched. */
'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(require('node:path').join(__dirname, '../frontend/static/js/account-favorites.js'), 'utf8');
const settle = () => new Promise(setImmediate);
const sample = () => [{id:11,name:'Sample mop',price_cents:4532,stock:6,image_url:'/static/images/default.svg'}, {id:-7,name:'Sample bundle',price_cents:9900,stock:0,image_url:'https://example.com/bundle.jpg'}];
function fixture(options = {}) {
  const config = {items:sample(),getStatus:200,deleteStatus:200,saved:false,...options};
  const nodes = new Map(), requests = []; let focus, release;
  const pending = new Promise(resolve => {release = resolve;});
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {id,hidden:['favorite-items','favorites-count','favorites-shop','favorites-signin'].includes(id),disabled:false,textContent:'',dataset:{},attrs:{},html:'',buttons:[],links:[],images:[],
      set innerHTML(value) {
        this.html = value;
        this.buttons = [...value.matchAll(/data-unsave="(-?\d+)"/g)].map(match => ({dataset:{unsave:match[1]},disabled:false,textContent:'Remove',closest(){return this;}}));
        this.links = [...value.matchAll(/class="tm-favorite-title"><a href="([^"]+)"/g)].map(match => ({href:match[1],focus(){focus = this.href;}}));
        this.images = [...value.matchAll(/class="tm-favorite-image" src="([^"]+)"/g)].map(match => ({src:match[1],addEventListener(type,handler){this[type] = handler;}}));
      },
      get innerHTML(){return this.html;},
      querySelectorAll(selector){return selector === 'img' ? this.images : selector === '[data-unsave]' ? this.buttons : this.links;},
      contains(button){return this.buttons.includes(button);},
      addEventListener(type,handler){this[type] = handler;},setAttribute(name,value){this.attrs[name] = value;},
      focus(){if (!this.hidden && !this.disabled) focus = this.id;},
    });
    return nodes.get(id);
  };
  vm.runInNewContext(source, {document:{getElementById:node},URL,fetch:async(path,args) => {
    requests.push({path,args}); const remove = args.method === 'DELETE';
    if (config.hold === (remove ? 'delete' : 'get')) await pending;
    if (remove ? config.deleteNetwork : config.getNetwork) throw Error('Simulated network failure');
    const status = remove ? config.deleteStatus : config.getStatus;
    return {status,ok:status < 400,json:async() => {
      if (remove ? config.deleteBadJSON : config.getBadJSON) throw Error('Simulated invalid JSON');
      return remove ? {saved:config.saved} : {items:config.items};
    }};
  }});
  return {config,node,requests,release,focus:() => focus,refresh:() => node('favorites-refresh').click(),remove:(index=0) => {const button=node('favorite-items').buttons[index];return node('favorite-items').click({target:button});}};
}
(async() => {
  const loaded = fixture(); await settle(); assert.equal(loaded.node('favorites-count').textContent,'2 saved products');
  assert.match(loaded.node('favorite-items').innerHTML,/\$45\.32/); assert.match(loaded.node('favorite-items').innerHTML,/Out of stock/);
  assert.match(loaded.node('favorite-items').innerHTML,/href="\/products\/-7"/,'Bundles retain their detail route');
  assert.equal(loaded.requests[0].args.credentials,'same-origin'); assert.equal(loaded.requests[0].args.cache,'no-store'); assert.equal(loaded.requests.length,1);
  const empty = fixture({items:[]}); await settle(); assert.equal(empty.node('favorites-state-title').textContent,'No saved products yet.'); assert(!empty.node('favorites-shop').hidden); assert(empty.node('favorite-items').hidden);
  const waiting = fixture({hold:'get'}); await waiting.refresh(); assert.equal(waiting.requests.length,1); waiting.release(); await settle();
  const remove = fixture({hold:'delete'}); await settle(); const first=remove.remove(),duplicate=remove.remove(),refresh=remove.refresh(); assert.equal(remove.requests.length,2); assert(remove.node('favorite-items').buttons.every(b=>b.disabled)); remove.release(); await Promise.all([first,duplicate,refresh]);
  assert.equal(remove.requests[1].path,'/api/account/favorites/11'); assert.equal(remove.requests[1].args.method,'DELETE'); assert.equal(remove.requests[1].args.credentials,'same-origin');
  assert.equal(remove.node('favorites-count').textContent,'1 saved product'); assert.equal(remove.focus(),'/products/-7'); assert.match(remove.node('favorites-feedback').textContent,/Removed Sample mop/);
  await remove.remove(); assert.equal(remove.requests[2].path,'/api/account/favorites/-7'); assert.equal(remove.node('favorites-count').textContent,'0 saved products'); assert.equal(remove.focus(),'favorites-state-title'); assert(!remove.node('favorites-shop').hidden);
  for (const options of [{getStatus:503},{getNetwork:true},{getBadJSON:true},{items:null},{items:[{...sample()[0],id:'11'}]},{items:[{...sample()[0],price_cents:-1}]},{items:[{...sample()[0],stock:null}]},{items:[sample()[0],sample()[0]]}]) {
    const f=fixture(options); await settle(); assert.equal(f.node('favorites-state').dataset.state,'error'); assert(f.node('favorites-shop').hidden); assert(f.node('favorite-items').hidden); assert(!f.node('favorites-refresh').disabled);
  }
  for (const options of [{deleteStatus:403},{deleteStatus:429},{deleteStatus:503},{deleteNetwork:true},{deleteBadJSON:true},{saved:true},{saved:null}]) {
    const f=fixture(options); await settle(); const html=f.node('favorite-items').innerHTML; await f.remove(); assert.equal(f.node('favorite-items').innerHTML,html,'Unconfirmed removals preserve the list'); assert.equal(f.node('favorites-count').textContent,'2 saved products'); assert.equal(f.node('favorites-feedback').dataset.state,'error'); assert(f.node('favorite-items').buttons.every(b=>!b.disabled));
  }
  const retry=fixture({getNetwork:true}); await settle(); retry.config.getNetwork=false; await retry.refresh(); assert.equal(retry.node('favorites-count').textContent,'2 saved products'); assert.equal(retry.focus(),'favorites-title');
  const stale=fixture(); await settle(); const html=stale.node('favorite-items').innerHTML; stale.config.getNetwork=true; await stale.refresh(); assert.equal(stale.node('favorite-items').innerHTML,html); assert(!stale.node('favorite-items').hidden);
  const uncertain=fixture({deleteBadJSON:true}); await settle(); await uncertain.remove(); uncertain.config.items=[]; await uncertain.refresh(); assert.equal(uncertain.node('favorites-count').textContent,'0 saved products');
  for (const options of [{getStatus:401},{deleteStatus:401}]) {
    const f=fixture(options); await settle(); if(options.deleteStatus)await f.remove(); assert.equal(f.node('favorite-items').innerHTML,''); assert(f.node('favorites-count').hidden); assert(!f.node('favorites-signin').hidden); assert(f.node('favorites-refresh').hidden); const count=f.requests.length; await f.refresh(); assert.equal(f.requests.length,count);
  }
  const hostile=fixture({items:[{...sample()[0],name:'<script>alert("name")</script>',image_url:'javascript:alert(1)'}]}); await settle(); const safe=hostile.node('favorite-items').innerHTML; assert(!safe.includes('<script>')); assert(safe.includes('&lt;script&gt;')); assert(!safe.includes('javascript:')); assert(safe.includes('/static/images/default.svg')); hostile.node('favorite-items').images[0].error(); assert.equal(hostile.node('favorite-items').images[0].src,'/static/images/default.svg');
  vm.runInNewContext(source,{document:{getElementById:()=>null}});
  console.log('Saved-product interactions passed: products/bundles, prices, stock, safe rendering, loading/empty/errors, guarded removal, focus, expired sessions and recovery.');
})().catch(error=>{console.error(error);process.exitCode=1;});
