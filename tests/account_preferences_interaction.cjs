/* Preference requests are simulated; no customer subscription is changed. */
'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync(require('node:path').join(__dirname, '../frontend/static/js/account-preferences.js'), 'utf8');
const settle = () => new Promise(setImmediate);
function fixture(options = {}) {
  const config = {getStatus:200, saved:'confirmed', postStatus:200, result:'unsubscribed', ...options};
  const nodes = new Map(), requests = [];
  let focus, release;
  const pending = new Promise(resolve => { release = resolve; });
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {id, textContent:'', hidden:['marketing-opt-out','marketing-join','marketing-signin'].includes(id), disabled:false, dataset:{}, attrs:{},
      addEventListener(type, handler) { this[type] = handler; },
      setAttribute(name, value) { this.attrs[name] = value; },
      focus() { if (!this.hidden && !this.disabled) focus = this.id; },
    });
    return nodes.get(id);
  };
  vm.runInNewContext(source, {document:{getElementById:node}, fetch:async(path, args) => {
    const post = args.method === 'POST'; requests.push({path, args});
    if (config.hold === (post ? 'post' : 'get')) await pending;
    if (post ? config.postNetwork : config.getNetwork) throw Error('Simulated network failure');
    const status = post ? config.postStatus : config.getStatus;
    return {status, ok:status < 400, json:async() => {
      if (post ? config.postBadJSON : config.getBadJSON) throw Error('Simulated invalid JSON');
      return {status:post ? config.result : config.saved};
    }};
  }});
  return {config, node, requests, release, focus:() => focus, refresh:() => node('marketing-refresh').click(), stop:() => node('marketing-opt-out').click()};
}
(async() => {
  for (const saved of ['confirmed','pending','unsubscribed','not_subscribed']) {
    const f = fixture({saved}); await settle();
    assert.equal(f.node('marketing-status').dataset.state, saved);
    assert.equal(f.node('marketing-opt-out').hidden, !['confirmed','pending'].includes(saved));
    assert.equal(f.node('marketing-join').hidden, !['unsubscribed','not_subscribed'].includes(saved));
    assert.equal(f.requests[0].args.credentials, 'same-origin'); assert.equal(f.requests[0].args.cache, 'no-store');
    assert.equal(f.requests.filter(r => r.args.method === 'POST').length, 0, 'Loading never changes a subscription');
  }
  const loading = fixture({hold:'get'}); await loading.stop(); await loading.refresh(); assert.equal(loading.requests.length, 1); assert(loading.node('marketing-refresh').disabled); loading.release(); await settle();
  const stop = fixture({hold:'post'}); await settle(); const first = stop.stop(), duplicate = stop.stop(), refresh = stop.refresh();
  assert.equal(stop.requests.length, 2); assert(stop.node('marketing-opt-out').disabled); stop.release(); await Promise.all([first, duplicate, refresh]);
  assert.equal(stop.requests[1].path, '/api/account/marketing/unsubscribe'); assert.equal(stop.requests[1].args.credentials, 'same-origin');
  assert.equal(stop.node('marketing-status').dataset.state, 'unsubscribed'); assert.equal(stop.focus(), 'marketing-status'); assert.equal(stop.node('marketing-feedback').dataset.state, 'success'); await stop.stop(); assert.equal(stop.requests.length, 2);
  const pending = fixture({saved:'pending'}); await settle(); assert.equal(pending.node('marketing-opt-out').textContent, 'Cancel signup'); await pending.stop(); assert.match(pending.node('marketing-feedback').textContent, /Signup cancelled/);
  const expired = fixture({getStatus:401}); await settle(); assert.equal(expired.node('marketing-status').textContent, 'Sign in needed'); assert.equal(expired.node('marketing-signin').hidden, false); await expired.stop(); await expired.refresh(); assert.equal(expired.requests.length, 1);
  const end = fixture({postStatus:401}); await settle(); await end.stop(); assert.equal(end.node('marketing-signin').hidden, false); assert.equal(end.node('marketing-join').hidden, true); assert.equal(end.focus(), 'marketing-status');
  for (const options of [{getStatus:403},{getStatus:429},{getStatus:503},{getBadJSON:true},{getNetwork:true},{saved:'unknown'},{saved:null}]) {
    const f = fixture(options); await settle(); assert.equal(f.node('marketing-status').textContent, 'Status unavailable'); assert.equal(f.node('marketing-join').hidden, true); assert.equal(f.node('marketing-opt-out').hidden, true); assert.equal(f.node('marketing-refresh').disabled, false);
  }
  for (const options of [{postStatus:403},{postStatus:429},{postStatus:503},{postBadJSON:true},{postNetwork:true},{result:'confirmed'},{result:null}]) {
    const f = fixture(options); await settle(); await f.stop(); assert.equal(f.node('marketing-status').dataset.state, 'confirmed', 'A failed or uncertain change must never become unsubscribed'); assert.equal(f.node('marketing-feedback').dataset.state, 'error'); assert.equal(f.node('marketing-opt-out').disabled, false);
  }
  const retry = fixture({getNetwork:true}); await settle(); retry.config.getNetwork = false; retry.config.saved = 'pending'; await retry.refresh(); assert.equal(retry.node('marketing-status').dataset.state, 'pending'); assert.equal(retry.focus(), 'marketing-status');
  const recheck = fixture({postBadJSON:true}); await settle(); await recheck.stop(); recheck.config.saved = 'unsubscribed'; await recheck.refresh(); assert.equal(recheck.node('marketing-status').dataset.state, 'unsubscribed'); assert.equal(recheck.node('marketing-feedback').textContent, '');
  const stale = fixture(); await settle(); stale.config.getNetwork = true; await stale.refresh(); assert.equal(stale.node('marketing-status').dataset.state, 'confirmed'); assert.equal(stale.node('marketing-refresh').textContent, 'Try again');
  vm.runInNewContext(source, {document:{getElementById:() => null}});
  console.log('Account preference interactions passed: saved states, consent separation, request locking, expiry, failures, uncertain changes, refresh and retry.');
})().catch(error => {console.error(error); process.exitCode = 1;});
