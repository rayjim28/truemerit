(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const money = cents => new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(cents/100);
  const api = async (url, opts = {}) => {
    let res;
    try {
      res = await fetch(url, {credentials:'same-origin', headers:{'Content-Type':'application/json'}, ...opts});
    } catch {
      throw new Error('Could not reach the store. Check your connection and verify the current record before retrying.');
    }
    const json = await res.json().catch(()=>null);
    if (res.status===401) throw new Error('Your admin session expired. Sign in again in a separate tab before retrying. Keep this page open to preserve unsaved changes.');
    if (res.status===403) throw new Error('This action was blocked. Verify your access and try again.');
    if (!res.ok) {
      if (res.status>=500) throw new Error('The service is temporarily unavailable. Verify the current record before retrying.' + (typeof json?.reference==='string' && /^[a-f0-9]{12}$/.test(json.reference) ? ' Support reference: '+json.reference : ''));
      throw new Error(typeof json?.detail==='string' ? json.detail : 'Request failed. Review the information and try again.');
    }
    if (json===null) throw new Error('The store returned an unexpected response. Verify the current record before retrying.');
    return json;
  };
  if ($('login-form')) {
    const form=$('login-form'),password=$('admin-password'),toggle=$('admin-password-toggle'),submit=$('admin-signin-submit'),status=$('login-status');
    let signingIn=false;
    const feedback=(message,state='')=>{status.textContent=message;status.dataset.state=state;};
    function setVisibility(visible){
      password.type=visible?'text':'password';
      toggle.textContent=visible?'Hide':'Show';
      toggle.setAttribute('aria-pressed',String(visible));
      toggle.setAttribute('aria-label',visible?'Hide password':'Show password');
    }
    toggle.hidden=false;
    setVisibility(false);
    toggle.addEventListener('click',()=>{if(!signingIn)setVisibility(password.type==='password');});
    password.addEventListener('input',()=>{if(!signingIn){feedback('');password.removeAttribute('aria-invalid');}});
    form.addEventListener('submit',async e=>{
      e.preventDefault();
      if(signingIn)return;
      const value=password.value;
      if(!value||value.length>500){feedback('Enter your admin password.','error');password.setAttribute('aria-invalid','true');password.focus();return;}
      signingIn=true;submit.disabled=true;toggle.disabled=true;password.readOnly=true;setVisibility(false);
      form.setAttribute('aria-busy','true');submit.textContent='Signing in…';feedback('Checking your credentials…');
      let accepted=false;
      try{
        const response=await fetch('/api/admin/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:value})});
        const result=await response.json().catch(()=>null);
        if(response.ok&&result?.ok===true){
          accepted=true;password.value='';feedback('Signed in. Opening dashboard…');location.reload();return;
        }
        if(response.status===401){feedback('Incorrect password. Please try again.','error');password.setAttribute('aria-invalid','true');}
        else if(response.status===429)feedback('Too many sign-in attempts. Try again later.','error');
        else if(response.status===503)feedback('Admin sign-in is temporarily unavailable. Contact the store administrator.','error');
        else feedback('Unable to sign in. Refresh the page and try again.','error');
      }catch{feedback('Could not connect to the store. Check your connection and try again.','error');}
      finally{
        if(!accepted){signingIn=false;submit.disabled=false;toggle.disabled=false;password.readOnly=false;form.setAttribute('aria-busy','false');submit.textContent='Sign in to dashboard';password.focus();}
      }
    });
    return;
  }
  let products = [], editingId = null, photos = [], busy = false;
  const names = {overview:['Store overview',"Here's a snapshot of your store."],inventory:['Product inventory','Manage prices, photos, drafts, and quantities.'],orders:['Customer orders','Track what your customers have purchased.'],settings:['Store settings','Control shipping, policies, and contact details.'],launch:['Launch readiness','Review the requirements for a safe public launch.'],bundles:['Bundles & offers','Create kits and set honest promotional prices.'],retention:['Marketing & retention','Monitor newsletter subscriptions and customer consent.'],analytics:['Store insights','Anonymous shopping activity and verified sales.']};
  function tab(which) {
    if (!names[which]) return;
    document.querySelectorAll('.admin-tab').forEach(el=>el.hidden=el.id!==`tab-${which}`);
    document.querySelectorAll('.side-nav').forEach(el=>el.classList.toggle('selected',el.dataset.tab===which));
    $('tab-title').textContent=names[which][0];$('tab-subtitle').textContent=names[which][1];
    if(which==='overview')summary();if(which==='analytics')loadAnalytics();if(which==='retention')loadRetention();if(which==='bundles')loadBundles();if(which==='inventory')loadProducts();if(which==='orders')loadOrders();if(which==='settings')loadSettings();if(which==='launch')loadLaunchReadiness();
  }
  const navigation = $('admin-navigation');
  const menuToggle = $('admin-menu-toggle');
  function closeMenu() {
    navigation.classList.remove('is-open');
    menuToggle.setAttribute('aria-expanded','false');
  }
  function syncNavigation() {
    navigation.querySelectorAll('.side-nav').forEach(button => {
      if (button.classList.contains('selected')) button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    });
    closeMenu();
  }
  menuToggle.hidden = false;
  navigation.classList.add('is-enhanced');
  menuToggle.addEventListener('click', () => {
    const opened = navigation.classList.toggle('is-open');
    menuToggle.setAttribute('aria-expanded', String(opened));
  });
  navigation.addEventListener('keydown', event => {
    if (event.key === 'Escape' && navigation.classList.contains('is-open')) {
      closeMenu(); menuToggle.focus();
    }
  });
  document.querySelectorAll('.side-nav').forEach(b=>b.addEventListener('click',()=>tab(b.dataset.tab)));
  navigation.addEventListener('click', event => {
    if (!event.target.closest('.side-nav')) return;
    syncNavigation();
    $('tab-title').focus();
  });
  document.querySelectorAll('[data-admin-jump]').forEach(button=>button.addEventListener('click',()=>{
    navigation.querySelector('[data-tab="'+button.dataset.adminJump+'"]')?.click();
  }));

  async function loadAnalytics(){
    const stats=$('v74-analytics-stats');
    stats.textContent='Loading insights…';
    try{
      const data=await api('/api/admin/analytics');
      const tiles=[['Storefront views',data.counts.page_view],['Product views',data.counts.product_view],['Add to bag',data.counts.add_to_cart],['Checkout starts',data.counts.checkout_start],['Newsletter requests',data.counts.newsletter_signup],['Demo orders',data.demo_orders],['Verified paid orders',data.paid_orders],['Verified revenue',money(data.verified_revenue_cents)],['Avg. paid order',money(data.average_paid_order_cents)],['Confirmed newsletter',data.newsletter_confirmed_total],['Repeat paid buyers',data.repeat_paid_buyers]];
      stats.innerHTML=tiles.map(([name,value])=>`<div class="v74-stat"><span>${esc(name)}</span><strong>${esc(value)}</strong></div>`).join('');
      const maximum=Math.max(1,...data.daily.map(x=>x.events));
      $('v74-daily-chart').innerHTML=data.daily.map(day=>`<div class="v74-chart-day" title="${esc(day.day)}: ${day.events} interactions"><span class="v74-bar" style="height:${Math.max(day.events?5:1,Math.round(100*day.events/maximum))}%"></span><small>${esc(day.day.slice(5))}</small></div>`).join('');
      const list=(items,type)=>items.length?items.map(p=>`<div class="v74-product-line"><strong>${esc(p.name)}</strong><span>${type==='popular'?`${p.views} views · ${p.adds} bag adds`:`${p.units} paid units · ${money(p.gross_cents)} item gross`}</span></div>`).join(''):'<p class="v74-empty">No data yet.</p>';
      $('v74-popular-products').innerHTML=list(data.popular_products,'popular');
      $('v74-paid-products').innerHTML=list(data.paid_product_sales,'paid');
      $('v74-analytics-note').textContent=data.note + ' Newsletter total covers all time; other metrics cover the last 30 days. Ad attribution is not connected.';
    }catch(err){
      stats.textContent=err.message;
      for(const id of ['v74-daily-chart','v74-popular-products','v74-paid-products'])$(id).replaceChildren();
      $('v74-analytics-note').textContent='Current analytics could not be loaded. Refresh to try again.';
    }
  }
  $('refresh-analytics').addEventListener('click',loadAnalytics);
  let retentionBusy=false;
  function retentionStatus(copy,state=''){
    const el=$('newsletter-admin-summary');el.textContent=copy;el.dataset.state=state;
  }
  async function loadRetention(){
    if(retentionBusy)return;
    retentionBusy=true;
    $('refresh-retention').disabled=true;
    $('retention-stats').setAttribute('aria-busy','true');
    retentionStatus('Refreshing subscriber counts…');
    try{
      const sub=await api('/api/admin/newsletter');
      const values=['confirmed','pending','unsubscribed'].map(state=>sub.counts?.[state]);
      if(values.some(n=>!Number.isSafeInteger(n)||n<0))throw Error('Invalid subscriber counts.');
      const total=values.reduce((sum,n)=>sum+n,0);
      const format=n=>n.toLocaleString('en-US');
      $('retention-total').textContent=format(total);
      ['confirmed','pending','unsubscribed'].forEach((state,i)=>{
        $('retention-'+state).textContent=format(values[i]);
        $('retention-bar-'+state).style.width=(total?values[i]/total*100:0)+'%';
      });
      $('retention-breakdown').setAttribute('aria-label',format(values[0])+' confirmed, '+format(values[1])+' pending, '+format(values[2])+' unsubscribed');
      $('retention-breakdown-note').textContent=total?format(values[0])+' of '+format(total)+' records are currently confirmed.':'No newsletter subscriptions recorded yet.';
      const delivery=$('retention-delivery-state');
      delivery.textContent=sub.email_delivery_configured?'SMTP settings detected · delivery unverified':'Email delivery not configured';
      delivery.dataset.state=sub.email_delivery_configured?'configured':'missing';
      retentionStatus('Subscriber counts up to date.','success');
    }catch{
      ['total','confirmed','pending','unsubscribed'].forEach(state=>$('retention-'+state).textContent='—');
      ['confirmed','pending','unsubscribed'].forEach(state=>$('retention-bar-'+state).style.width='0%');
      $('retention-breakdown').setAttribute('aria-label','Subscription data unavailable');
      $('retention-breakdown-note').textContent='Subscription data unavailable. Refresh to try again.';
      $('retention-delivery-state').textContent='Configuration unknown';
      $('retention-delivery-state').dataset.state='unknown';
      retentionStatus('Unable to load subscriber counts. Please refresh.','error');
    }finally{
      retentionBusy=false;$('refresh-retention').disabled=false;$('retention-stats').setAttribute('aria-busy','false');
    }
  }
  $('refresh-retention').addEventListener('click',loadRetention);
  document.querySelector('[data-retention-settings]').addEventListener('click',()=>{
    navigation.querySelector('[data-tab="settings"]')?.click();
  });
  // Deferred coupon controls remain hidden; do not load or mutate promotion data here.
  let summaryBusy = false;
  async function summary(){
    if (summaryBusy) return;
    summaryBusy = true;
    const feedback = $('summary-feedback'), refresh = $('refresh-summary');
    refresh.disabled = true;
    $('summary-metrics').setAttribute('aria-busy','true');
    feedback.textContent = 'Refreshing store summary…'; feedback.dataset.state = 'loading';
    try {
      const d = await api('/api/admin/summary');
      const count = value => new Intl.NumberFormat('en-US').format(value);
      $('stat-products').textContent = count(d.products);
      $('stat-orders').textContent = count(d.orders);
      $('stat-revenue').textContent = money(d.revenue_cents);
      $('stat-stock').textContent = count(d.stock);
      $('stat-order-note').textContent = 'All statuses · ' + count(d.demo_orders) + ' demo';
      feedback.textContent = 'Summary up to date.'; feedback.dataset.state = 'success';
    } catch {
      feedback.textContent = 'Unable to refresh the summary. Any displayed totals may be out of date.';
      feedback.dataset.state = 'error';
    } finally {
      summaryBusy = false; refresh.disabled = false;
      $('summary-metrics').setAttribute('aria-busy','false');
    }
  }
  $('refresh-summary').addEventListener('click',summary);
  let inventoryBusy = false, inventoryLoading = false, inventoryReady = false;
  const inventoryNumber = value => new Intl.NumberFormat('en-US').format(value);
  const inventoryState = p => p.active ? 'live' : p.price_cents === 0 ? 'draft' : 'hidden';
  function inventoryFeedback(copy, state = '') {
    const el = $('inventory-feedback');
    el.textContent = copy; el.dataset.state = state;
  }
  function inventoryControls() {
    const locked = inventoryBusy || inventoryLoading;
    $('inventory-refresh').disabled = locked;
    $('inventory-table-wrap').setAttribute('aria-busy', String(locked));
    $('inventory-body').querySelectorAll('button').forEach(button => {
      button.disabled = locked || button.dataset.unavailable === 'true';
    });
  }
  function renderInventory() {
    if (!inventoryReady) return;
    const search = $('inventory-search').value.trim().toLowerCase();
    const filter = $('inventory-filter').value;
    const shown = products.filter(p => {
      const matches = [p.name, p.category, p.sku].some(value => String(value ?? '').toLowerCase().includes(search));
      const state = inventoryState(p);
      return matches && (filter === 'all' || filter === state || (filter === 'low' && p.stock < 5) || (filter === 'out' && p.stock === 0));
    });
    $('inventory-count').textContent = inventoryNumber(shown.length) + ' of ' + inventoryNumber(products.length) + ' products';
    $('inventory-body').innerHTML = shown.length ? shown.map(p => {
      const state = inventoryState(p);
      const name = esc(p.name), id = esc(p.id);
      const stockNote = p.stock === 0 ? '<small class="tm-inventory-stock-note out">Out of stock</small>' : p.stock < 5 ? '<small class="tm-inventory-stock-note low">Low stock</small>' : '';
      return `<tr data-inventory-id="${id}"><td data-label="Product"><div class="admin-product"><img src="${esc(p.image_url || '/static/images/default.svg')}" alt="" loading="lazy"><div><strong>${name}</strong><span>${esc(p.category)}${p.sku ? ' · ' + esc(p.sku) : ''}</span></div></div></td><td data-label="Price"><strong>${p.price_cents ? money(p.price_cents) : '<span class="no-price">Not set</span>'}</strong></td><td data-label="In stock"><div class="stock-control"><button type="button" data-adjust="${id}" data-change="-1" aria-label="Subtract one unit from ${name}" data-unavailable="${p.stock === 0}">−</button><span aria-label="Stock quantity">${inventoryNumber(p.stock)}</span><button type="button" data-adjust="${id}" data-change="1" aria-label="Add one unit to ${name}">+</button></div>${stockNote}</td><td data-label="Status"><span class="status-pill tm-inventory-state ${state}">${state === 'live' ? 'Live' : state === 'draft' ? 'Draft' : 'Hidden'}</span></td><td data-label="Manage"><div class="catalog-manage-actions"><button type="button" class="edit-action" data-edit="${id}">Edit</button>${p.active ? `<button type="button" class="archive-action" data-archive="${id}" title="Hide this product from customers">Archive</button>` : `<button type="button" class="archive-action" data-delete="${id}" title="Permanently remove an eligible unpublished product">Delete</button>`}</div></td></tr>`;
    }).join('') : '<tr class="tm-inventory-empty"><td colspan="5" class="empty-admin">' + (products.length ? 'No products match your search and filters.' : 'No products yet. Add your first product to get started.') + '</td></tr>';
    inventoryControls();
  }
  async function loadProducts() {
    if (inventoryLoading) return false;
    inventoryLoading = true;
    inventoryControls();
    inventoryFeedback('Refreshing inventory…', 'loading');
    try {
      products = await api('/api/admin/products');
      inventoryReady = true;
      renderInventory();
      inventoryFeedback('');
      return true;
    } catch {
      inventoryFeedback('Unable to load inventory. Displayed records may be out of date. Try refreshing.', 'error');
      inventoryReady = false;
      $('inventory-count').textContent = 'Inventory unavailable';
      $('inventory-body').innerHTML = '<tr class="tm-inventory-empty"><td colspan="5" class="empty-admin">Unable to load products.</td></tr>';
      return false;
    } finally {
      inventoryLoading = false;
      inventoryControls();
    }
  }
  $('inventory-search').addEventListener('input', renderInventory);
  $('inventory-filter').addEventListener('change', renderInventory);
  $('inventory-refresh').addEventListener('click', () => { if (!inventoryBusy) loadProducts(); });
  // Bundle stock is derived from component products, never adjusted independently.
  let bundles=[], bundleProducts=[], editingBundle=null, bundleBusy=false, bundleReady=false;
  const bundleForm=$('bundle-form');
  const bundleRows=$('bundle-components');
  function bundleStatus(message,state='') {
    $('bundle-form-status').textContent=message;
    $('bundle-form-status').dataset.state=state;
  }
  function bundleListStatus(message,state='') {
    $('bundle-list-feedback').textContent=message;
    $('bundle-list-feedback').dataset.state=state;
  }
  function bundleControls(){
    $('new-bundle').disabled=bundleBusy||!bundleReady;
    $('bundle-refresh').disabled=bundleBusy;
    $('bundle-body').querySelectorAll('button').forEach(el=>el.disabled=bundleBusy||!bundleReady);
    bundleForm.querySelectorAll('input,select,textarea,button').forEach(el=>el.disabled=bundleBusy);
    $('bundle-add-component').disabled=bundleBusy||bundleRows.children.length>=10;
    bundleRows.querySelectorAll('[data-remove-bundle-row]').forEach(el=>el.disabled=bundleBusy||bundleRows.children.length<=2);
    $('bundle-save').textContent=bundleBusy?'Working…':'Save bundle';
    bundleForm.setAttribute('aria-busy',String(bundleBusy));
  }
  function bundleRow(item){
    const options=bundleProducts.map(p=>'<option value="'+esc(p.id)+'" '+(p.id===item?.product_id?'selected':'')+'>'+esc(p.name)+(!p.active?' (hidden)':!p.price_cents?' (unpriced)':'')+'</option>').join('');
    const missing=item?.product_id&&!bundleProducts.some(p=>p.id===item.product_id)?'<option value="'+esc(item.product_id)+'" selected>Unavailable product</option>':'';
    return '<div class="v72-component"><label>Product<select aria-label="Included product" required><option value="">Choose product</option>'+options+missing+'</select></label><label>Units<input type="number" min="1" max="30" step="1" required aria-label="Units of product" value="'+esc(item?.quantity||1)+'"></label><button type="button" data-remove-bundle-row aria-label="Remove product">×</button></div>';
  }
  function bundleParts(){
    return [...bundleRows.children].map(row=>({product_id:Number(row.querySelector('select').value),quantity:Number(row.querySelector('input').value)}));
  }
  function bundleEstimate(){
    const components=bundleParts(),ids=components.map(x=>x.product_id);
    const selected=components.map(x=>bundleProducts.find(p=>p.id===x.product_id));
    const el=$('bundle-estimate');
    if(components.length<2||selected.some(p=>!p)||new Set(ids).size!==ids.length||components.some(x=>!Number.isInteger(x.quantity)||x.quantity<1||x.quantity>30)){
      el.textContent='Choose distinct products and valid quantities to preview retail value and available kits.';return;
    }
    if(selected.some(p=>!p.active||p.price_cents<=0)){
      el.textContent='Some products are hidden or unpriced. This bundle can be saved as a draft, but cannot go live.';return;
    }
    const retail=selected.reduce((sum,p,i)=>sum+p.price_cents*components[i].quantity,0);
    const available=Math.min(...selected.map((p,i)=>Math.floor(p.stock/components[i].quantity)));
    const price=Math.round(Number(bundleForm.elements.price.value)*100);
    el.textContent='Estimated retail value: '+money(retail)+' · Available kits: '+available+(price>0&&price<retail?' · Savings: '+money(retail-price):' · No advertised savings')+'. Based on loaded inventory; final values are calculated by the server.';
  }
  function showBundleForm(bundle){
    if(bundleBusy||!bundleReady)return;
    editingBundle=bundle?.bundle_id||null;
    bundleForm.hidden=false;bundleForm.reset();$('bundle-photo-upload').value='';bundleStatus('');
    $('bundle-form-title').textContent=bundle?'Edit bundle':'Create bundle';
    for(const field of ['name','description','badge'])bundleForm.elements[field].value=bundle?.[field]||'';
    bundleForm.elements.image_url.value=bundle?.custom_image_url||'';
    bundleForm.elements.price.value=bundle?.price_cents?(bundle.price_cents/100).toFixed(2):'';
    bundleForm.elements.active.checked=!!bundle?.active;
    bundleForm.elements.featured.checked=!!bundle?.featured;
    const rows=bundle?.components?.map(x=>({product_id:x.id,quantity:x.qty}))||[{},{}];
    while(rows.length<2)rows.push({});
    bundleRows.innerHTML=rows.map(bundleRow).join('');
    bundleControls();bundleEstimate();$('bundle-form-title').focus();bundleForm.scrollIntoView({block:'start'});
  }
  async function refreshBundleData(){
    try{
      [bundleProducts,bundles]=await Promise.all([api('/api/admin/products'),api('/api/admin/bundles')]);
      bundleReady=true;
      $('bundle-count').textContent=bundles.length+' '+(bundles.length===1?'bundle':'bundles');
      $('bundle-body').innerHTML=bundles.length?bundles.map(b=>{
        const live=b.active&&b.components_valid&&b.price_cents>0;
        const state=live?'Live':b.active?'Unavailable':b.price_cents?'Hidden':'Draft';
        return '<tr><td data-label="Bundle"><div class="admin-product"><img alt="" src="'+esc(b.image_url||'/static/images/default.svg')+'"><div><strong>'+esc(b.name)+'</strong><span>'+b.components.map(c=>esc(c.qty)+' × '+esc(c.name)).join(' · ')+'</span></div></div></td><td data-label="Price"><strong>'+(b.price_cents?money(b.price_cents):'Not set')+'</strong>'+(b.save_cents?'<small class="v72-savings">Save '+money(b.save_cents)+'</small>':'')+'</td><td data-label="Available kits">'+esc(b.stock)+'</td><td data-label="Status"><span class="status-pill tm-bundle-state '+(live?'live':'inactive')+'">'+state+'</span></td><td data-label="Manage"><div class="catalog-manage-actions"><button type="button" class="edit-action" data-edit-bundle="'+esc(b.bundle_id)+'">Edit</button>'+(b.active?'<button type="button" data-archive-bundle="'+esc(b.bundle_id)+'">Archive</button>':'')+'</div></td></tr>';
      }).join(''):'<tr class="tm-bundle-empty"><td colspan="5">No bundles yet. Create your first kit.</td></tr>';
      bundleListStatus('');return true;
    }catch{
      bundleReady=false;$('bundle-count').textContent='Bundles unavailable';
      $('bundle-body').innerHTML='<tr class="tm-bundle-empty"><td colspan="5">Unable to load bundles.</td></tr>';
      bundleListStatus('Unable to refresh bundles. Please try again.','error');return false;
    }
  }
  async function loadBundles(){
    if(bundleBusy||!bundleForm.hidden)return;
    bundleBusy=true;bundleControls();bundleListStatus('Loading bundles…');
    try{await refreshBundleData();}finally{bundleBusy=false;bundleControls();}
  }
  $('bundle-refresh').addEventListener('click',()=>{
    if(!bundleForm.hidden){bundleStatus('Save or cancel your current edit before refreshing.','error');return;}
    loadBundles();
  });
  $('new-bundle').addEventListener('click',()=>{
    if(!bundleForm.hidden){bundleStatus('Save or cancel your current edit first.','error');return;}
    showBundleForm(null);
  });
  $('bundle-cancel').addEventListener('click',()=>{if(bundleBusy)return;bundleForm.hidden=true;editingBundle=null;$('new-bundle').focus();});
  $('bundle-photo-upload').addEventListener('change',async event=>{
    const file=event.target.files?.[0];if(!file||bundleBusy)return;
    if(!['image/jpeg','image/png','image/webp'].includes(file.type)||!file.size||file.size>5*1024*1024){
      bundleStatus('Choose a nonempty JPG, PNG or WebP image up to 5 MB.','error');event.target.value='';return;
    }
    const form=new FormData();form.append('file',file);
    bundleBusy=true;bundleControls();bundleStatus('Uploading photo…');
    try{
      const data=await api('/api/admin/upload-image',{method:'POST',body:form,headers:{}});
      if(typeof data.url!=='string'||!data.url)throw Error('Photo upload could not be confirmed.');
      bundleForm.elements.image_url.value=data.url;
      bundleStatus('Photo uploaded. Save the bundle to use it.','success');
    }catch(err){bundleStatus(err.message,'error');}
    finally{event.target.value='';bundleBusy=false;bundleControls();}
  });
  $('bundle-clear-photo').addEventListener('click',()=>{
    if(bundleBusy)return;
    bundleForm.elements.image_url.value='';$('bundle-photo-upload').value='';
    bundleStatus('Custom image cleared. Save to use an included product image.','success');
  });
  $('bundle-add-component').addEventListener('click',()=>{
    if(bundleBusy||bundleRows.children.length>=10)return;
    bundleRows.insertAdjacentHTML('beforeend',bundleRow({}));bundleControls();bundleEstimate();
    bundleRows.lastElementChild.querySelector('select').focus();
  });
  bundleRows.addEventListener('click',e=>{
    const button=e.target.closest('[data-remove-bundle-row]');
    if(bundleBusy||!button||bundleRows.children.length<=2)return;
    button.closest('.v72-component').remove();bundleControls();bundleEstimate();$('bundle-add-component').focus();
  });
  bundleRows.addEventListener('input',bundleEstimate);
  bundleRows.addEventListener('change',bundleEstimate);
  bundleForm.elements.price.addEventListener('input',bundleEstimate);
  $('bundle-body').addEventListener('click',async e=>{
    if(bundleBusy||!bundleReady)return;
    const edit=e.target.closest('[data-edit-bundle]'),archive=e.target.closest('[data-archive-bundle]');
    if(!edit&&!archive)return;
    if(!bundleForm.hidden){bundleStatus('Save or cancel your current edit first.','error');return;}
    if(edit){const bundle=bundles.find(b=>b.bundle_id===Number(edit.dataset.editBundle));if(bundle)showBundleForm(bundle);return;}
    if(!confirm('Archive this bundle? Existing orders will stay in history.'))return;
    bundleBusy=true;bundleControls();bundleListStatus('Archiving bundle…');
    try{
      await api('/api/admin/bundles/'+Number(archive.dataset.archiveBundle)+'/archive',{method:'POST'});
      if(await refreshBundleData())bundleListStatus('Bundle archived.','success');
    }catch(err){bundleListStatus(err.message,'error');}
    finally{bundleBusy=false;bundleControls();}
  });
  bundleForm.addEventListener('submit',async e=>{
    e.preventDefault();if(bundleBusy||!bundleReady)return;
    const f=bundleForm.elements,components=bundleParts(),ids=components.map(x=>x.product_id);
    const raw=f.price.value.trim(),price_cents=raw?Math.round(Number(raw)*100):0;
    const selected=components.map(x=>bundleProducts.find(p=>p.id===x.product_id));
    let error='';
    if(f.name.value.trim().length<2)error='Enter a bundle name with at least two characters.';
    else if(f.price.validity.badInput||f.price.validity.stepMismatch||!Number.isInteger(price_cents)||price_cents<0||price_cents>100000000)error='Enter a valid price from $0 to $1,000,000.';
    else if(components.length<2||components.length>10||selected.some(p=>!p)||new Set(ids).size!==ids.length)error='Choose 2–10 different existing products.';
    else if(components.some(x=>!Number.isInteger(x.quantity)||x.quantity<1||x.quantity>30))error='Enter a whole quantity from 1 to 30 for each component.';
    else if(f.active.checked&&(!price_cents||selected.some(p=>!p.active||p.price_cents<=0)))error='Set a bundle price and publish and price all included products before publishing.';
    if(error){bundleStatus(error,'error');return;}
    const data={name:f.name.value.trim(),description:f.description.value.trim(),price_cents,image_url:f.image_url.value.trim(),badge:f.badge.value.trim()||'BUNDLE OFFER',active:f.active.checked,featured:f.featured.checked,components};
    const id=editingBundle;
    bundleBusy=true;bundleControls();bundleStatus('Saving bundle…');
    try{
      await api(id?'/api/admin/bundles/'+id:'/api/admin/bundles',{method:id?'PATCH':'POST',body:JSON.stringify(data)});
      bundleForm.hidden=true;editingBundle=null;
      if(await refreshBundleData())bundleListStatus(id?'Bundle updated.':'Bundle created.','success');
      summary();
    }catch(err){bundleStatus(err.message,'error');}
    finally{bundleBusy=false;bundleControls();}
  });

  let orderRecords=[], ordersBusy=false, ordersReady=false;
  const paymentLabels={paid:'Paid',demo:'Demo · not charged',refunded:'Refunded',partially_refunded:'Partially refunded',pending:'Pending payment',payment_failed:'Payment failed',checkout_error:'Checkout failed',checkout_expired:'Checkout expired',expired:'Expired'};
  const fulfillmentLabels={unfulfilled:'Unfulfilled',processing:'Processing',shipped:'Shipped',delivered:'Delivered'};
  const paymentLabel=status=>paymentLabels[status]||String(status||'Unknown').replaceAll('_',' ');
  function ordersFeedback(copy,state=''){
    const el=$('orders-feedback');el.textContent=copy;el.dataset.state=state;
  }
  function orderControls(){
    $('refresh-orders').disabled=ordersBusy;
    $('orders-table-wrap').setAttribute('aria-busy',String(ordersBusy));
    $('orders-body').querySelectorAll('button,input,select').forEach(el=>el.disabled=ordersBusy||!ordersReady||el.dataset.locked==='true');
  }
  function orderRow(o){
    const simulated=o.status==='demo', changeable=simulated||o.status==='paid';
    const id=esc(o.id), short=esc(String(o.id).slice(0,8)), url='/api/admin/orders/'+encodeURIComponent(o.id);
    const status=o.fulfillment_status||'unfulfilled';
    const addr=o.shipping_details?.address||o.shipping_details?.address_details||o.shipping_details?.shipping_details?.address||{};
    const address=[o.shipping_details?.name,addr.line1,addr.line2,[addr.city,addr.state,addr.postal_code].filter(Boolean).join(' '),addr.country].filter(Boolean).map(line=>'<span>'+esc(line)+'</span>').join('');
    const paymentNote=o.status==='refunded'?'Refunded in full · do not ship':o.status==='partially_refunded'?'Partially refunded · review before fulfillment':'Fulfillment unavailable for this payment status.';
    const controls=changeable?'<div class="order-actions"><label>Delivery status<select data-fulfillment="'+id+'" data-locked="'+(status==='delivered')+'" aria-label="Fulfillment status for order '+short+'">'+Object.entries(fulfillmentLabels).map(([value,label])=>'<option value="'+value+'" '+(value===status?'selected':'')+'>'+label+'</option>').join('')+'</select></label><label>Carrier<input data-carrier="'+id+'" maxlength="80" placeholder="e.g. USPS" value="'+esc(o.carrier||'')+'"></label><label>Tracking number<input data-tracking="'+id+'" maxlength="120" placeholder="Tracking number" value="'+esc(o.tracking_number||'')+'"></label><button type="button" data-save-fulfillment="'+id+'">Save fulfillment</button><small>'+(simulated?'Demo only · no real shipment':'Use actual shipment information.')+'</small></div>':'<p class="orders-note">'+esc(paymentNote)+'</p><small class="tm-order-tracking-readonly">'+esc(o.carrier||'')+(o.tracking_number?' · '+esc(o.tracking_number):'')+'</small>';
    const sync=o.payment_mode==='stripe'&&['paid','partially_refunded','refunded'].includes(o.status)?'<button class="btn btn-outline" type="button" data-sync-refund="'+id+'">Sync Stripe refunds</button>':'';
    const recorded=Number(o.paid_total_cents)||0;
    const total=recorded||Math.max(0,(Number(o.subtotal_cents)||0)+(Number(o.shipping_cents)||0)+(Number(o.tax_cents)||0)-(Number(o.discount_cents)||0));
    const paymentClass=o.status==='paid'?'paid':simulated?'demo':['refunded','partially_refunded'].includes(o.status)?'refunded':'unpaid';
    const items=(o.items||[]).map(item=>'<li>'+esc(item.name)+' <span>× '+esc(Number(item.qty)||0)+'</span></li>').join('');
    return '<tr data-order-id="'+id+'"><td data-label="Order"><strong>#'+short+'</strong><small>'+esc((o.created_at||'').slice(0,10))+'</small><button type="button" class="tm-order-copy" data-copy-order="'+id+'">Copy full ID</button></td><td data-label="Customer"><strong>'+esc(o.email||'No email')+'</strong><div class="order-address">'+address+'</div></td><td data-label="Items"><ul class="tm-order-items">'+items+'</ul></td><td data-label="Total"><strong>'+money(total)+'</strong><small>'+(simulated?'Demo total · not charged':recorded?'Recorded payment total':'Order total · payment not confirmed')+'</small>'+(o.tax_cents?'<small>Sales tax '+money(o.tax_cents)+'</small>':'')+(o.refunded_cents?'<small>Refunded '+money(o.refunded_cents)+'</small>':'')+'</td><td data-label="Payment"><span class="status-pill tm-order-payment '+paymentClass+'">'+esc(paymentLabel(o.status))+'</span></td><td data-label="Fulfillment / tracking"><details class="tm-order-detail"><summary>'+esc(fulfillmentLabels[status]||status)+'</summary>'+controls+'<div class="tm-order-email-links"><a class="v6-preview-email" href="'+url+'/email-preview" target="_blank" rel="noopener">Order email preview</a><a class="v6-preview-email" href="'+url+'/email-preview?kind=shipping_update" target="_blank" rel="noopener">Shipping email preview</a></div><div class="stripe-reconcile-action">'+sync+'</div><p class="tm-order-row-feedback" role="status"></p></details></td></tr>';
  }
  function filterOrders(){
    if(!ordersReady)return;
    const search=$('orders-search').value.trim().toLowerCase(), payment=$('orders-payment-filter').value, delivery=$('orders-fulfillment-filter').value;
    let count=0;
    $('orders-body').querySelectorAll('[data-order-id]').forEach(row=>{
      const o=orderRecords.find(record=>String(record.id)===row.dataset.orderId);
      if(!o)return;
      const match=[o.id,o.email,...(o.items||[]).map(item=>item.name)].some(value=>String(value||'').toLowerCase().includes(search));
      const isRefund=['refunded','partially_refunded'].includes(o.status);
      const payMatch=payment==='all'||(payment==='refunded'?isRefund:payment==='unpaid'?!isRefund&&!['paid','demo'].includes(o.status):o.status===payment);
      row.hidden=!(match&&payMatch&&(delivery==='all'||(o.fulfillment_status||'unfulfilled')===delivery));
      if(!row.hidden)count++;
    });
    $('orders-count').textContent=count+' of '+orderRecords.length+' orders'+(!count&&orderRecords.length?' · No matching orders':'');
  }
  async function refreshOrderData(){
    try{
      orderRecords=await api('/api/admin/orders');
      ordersReady=true;
      $('orders-body').innerHTML=orderRecords.length?orderRecords.map(orderRow).join(''):'<tr class="tm-orders-empty"><td colspan="6">No orders placed yet.</td></tr>';
      filterOrders();ordersFeedback('');return true;
    }catch{
      ordersReady=false;orderRecords=[];
      $('orders-body').innerHTML='<tr class="tm-orders-empty"><td colspan="6">Unable to load orders.</td></tr>';
      $('orders-count').textContent='Orders unavailable';
      ordersFeedback('Unable to refresh orders. Please try again.','error');return false;
    }
  }
  async function loadOrders(){
    if(ordersBusy)return;
    ordersBusy=true;orderControls();ordersFeedback('Refreshing orders…');
    try{await refreshOrderData();}finally{ordersBusy=false;orderControls();}
  }
  $('orders-search').addEventListener('input',filterOrders);
  $('orders-payment-filter').addEventListener('change',filterOrders);
  $('orders-fulfillment-filter').addEventListener('change',filterOrders);
  $('orders-body').addEventListener('click',async e=>{
    const copy=e.target.closest('[data-copy-order]');
    if(copy){try{await navigator.clipboard.writeText(copy.dataset.copyOrder);ordersFeedback('Order ID copied.','success');}catch{ordersFeedback('Full order ID: '+copy.dataset.copyOrder);}return;}
    const sync=e.target.closest('[data-sync-refund]'),btn=e.target.closest('[data-save-fulfillment]'),action=sync||btn;
    if(!action||ordersBusy||!ordersReady||action.disabled)return;
    const row=action.closest('[data-order-id]'),id=row.dataset.orderId;
    const o=orderRecords.find(record=>String(record.id)===id);
    if(!o)return;
    const feedback=row.querySelector('.tm-order-row-feedback');
    let payload;
    if(btn){
      payload={status:row.querySelector('[data-fulfillment]').value,carrier:row.querySelector('[data-carrier]').value.trim(),tracking_number:row.querySelector('[data-tracking]').value.trim()};
      if(!/^[A-Za-z0-9 _.-]{0,80}$/.test(payload.carrier)||!/^[A-Za-z0-9 _/#.-]{0,120}$/.test(payload.tracking_number)){feedback.textContent='Enter a valid carrier and tracking number.';feedback.dataset.state='error';return;}
    }
    ordersBusy=true;orderControls();feedback.textContent=sync?'Checking existing Stripe refunds…':'Saving fulfillment…';feedback.dataset.state='';
    try{
      const url='/api/admin/orders/'+encodeURIComponent(id);
      const result=await api(url+(sync?'/sync-stripe-refunds':'/fulfillment'),sync?{method:'POST'}:{method:'PATCH',body:JSON.stringify(payload)});
      // Replace only the updated row, preserving unsaved fields in other orders.
      let updated=result;
      if(sync){
        try{const records=await api('/api/admin/orders');updated=records.find(record=>String(record.id)===id);}
        catch{updated=null;}
      }
      const message=sync?'Stripe verified: '+paymentLabel(result.status)+' · '+money(result.refunded_cents)+' refunded.':'Fulfillment updated.';
      if(updated&&String(updated.id)===id){
        orderRecords=orderRecords.map(record=>String(record.id)===id?updated:record);
        row.outerHTML=orderRow(updated);
        const next=[...$('orders-body').querySelectorAll('[data-order-id]')].find(el=>el.dataset.orderId===id);
        if(next){next.querySelector('details').open=true;next.querySelector('summary').focus();}
        filterOrders();ordersFeedback(message,'success');
      }else{
        ordersReady=false;ordersFeedback(message+' Refresh orders before making another change.','error');
      }
      summary();
    }catch(err){feedback.textContent=err.message||'Unable to update order.';feedback.dataset.state='error';}
    finally{ordersBusy=false;orderControls();}
  });
  $('inventory-body').addEventListener('click', async e => {
    const adjust=e.target.closest('[data-adjust]'), edit=e.target.closest('[data-edit]'), archive=e.target.closest('[data-archive]'), remove=e.target.closest('[data-delete]');
    const action = adjust || edit || archive || remove;
    if (!action || action.disabled || inventoryBusy || inventoryLoading || !inventoryReady) return;
    const id = Number(action.dataset.adjust || action.dataset.edit || action.dataset.archive || action.dataset.delete);
    const product = products.find(p => p.id === id);
    if (!product) return;
    if (edit) return openModal(product);
    if (archive && !confirm(`Hide "${product.name}" from the store? Its order history will be preserved.`)) return;
    if (remove && !confirm(`Permanently delete unpublished product "${product.name}"? This cannot be undone.`)) return;
    inventoryBusy = true;
    inventoryControls();
    inventoryFeedback('Saving inventory change…', 'loading');
    try {
      const root = '/api/admin/products/' + id;
      if (adjust) await api(root + '/stock', {method:'POST', body:JSON.stringify({change:Number(adjust.dataset.change)})});
      else if (archive) await api(root + '/archive', {method:'POST'});
      else await api(root, {method:'DELETE'});
      const refreshed = await loadProducts();
      if (refreshed) inventoryFeedback(adjust ? 'Stock updated.' : archive ? 'Product archived.' : 'Product deleted.', 'success');
      else inventoryFeedback('Change saved, but inventory could not refresh. Refresh before making another change.', 'error');
      summary();
    } catch (err) {
      inventoryFeedback(err.message || 'Unable to save the change.', 'error');
    } finally {
      inventoryBusy = false;
      inventoryControls();
      const row = $('inventory-body').querySelector('[data-inventory-id="' + id + '"]');
      const selector = adjust ? '[data-change="' + adjust.dataset.change + '"]' : '[data-edit]';
      const next = row?.querySelector(selector);
      if (next && !next.disabled) next.focus();
      else $('inventory-refresh').focus();
    }
  });
  let editorReturnFocus = null, editorScroll = '';
  const editor = $('product-form');
  function editorStatus(message, state = '') {
    const node = $('product-status');
    node.textContent = message; node.dataset.state = state;
  }
  function photoFeedback(message) { $('editor-photo-feedback').textContent = message; }
  function releasePhoto(photo){if(photo?.preview)URL.revokeObjectURL(photo.preview);}
  const editorFields = ['name','category','sku','price','stock'];
  function editorError(name, message) {
    editor.elements[name].setAttribute('aria-invalid', String(Boolean(message)));
    $('editor-' + name + '-error').textContent = message;
  }
  function descriptionCount() {
    $('editor-description-count').textContent = editor.elements.description.value.length.toLocaleString('en-US') + ' / 2,000 characters';
  }
  function openModal(p) {
    if(busy || !$('product-modal').hidden)return;
    editorReturnFocus = document.activeElement;
    editorScroll = document.body.style.overflow;
    photos.forEach(releasePhoto); photos=[];
    editingId=p?.id||null;
    editor.reset(); $('image-link').value=''; $('product-photos').value='';
    editorStatus(''); photoFeedback('');
    editorFields.forEach(name=>editorError(name,''));
    $('modal-title').textContent=p?'Edit product':'Add a product';
    if(p){for(const key of ['name','category','description','sku','badge','stock'])editor.elements[key].value=p[key]??'';
      editor.elements.price.value=p.price_cents?(p.price_cents/100).toFixed(2):'';
      editor.elements.active.checked=p.active;editor.elements.featured.checked=p.featured;editor.elements.wholesale_available.checked=!!p.wholesale_available;
      photos=[p.image_url,...(p.additional_images||[])].filter(Boolean).map(url=>({url}));
    } else {editor.elements.active.checked=false;editor.elements.category.value='Cleaning Essentials';editor.elements.stock.value='0';}
    descriptionCount();renderPhotos();$('product-modal').hidden=false;
    document.querySelector('.admin-layout').inert=true;document.body.style.overflow='hidden';
    $('product-modal').querySelector('.product-modal').scrollTop=0;$('modal-title').focus();
  }
  function closeModal(){
    if(busy || $('product-modal').hidden)return;
    $('product-modal').hidden=true;document.querySelector('.admin-layout').inert=false;document.body.style.overflow=editorScroll;
    photos.forEach(releasePhoto);photos=[];
    if(editorReturnFocus?.isConnected && editorReturnFocus.getClientRects().length)editorReturnFocus.focus();
    else $('add-product').focus();
  }
  $('add-product').addEventListener('click',()=>openModal());
  $('overview-add').addEventListener('click',()=>{tab('inventory');syncNavigation();openModal();});
  $('close-modal').addEventListener('click',closeModal);$('cancel-product').addEventListener('click',closeModal);
  $('product-modal').addEventListener('click',e=>{if(e.target===$('product-modal'))closeModal();});
  window.addEventListener('keydown',e=>{
    if($('product-modal').hidden)return;
    if(e.key==='Escape'){e.preventDefault();closeModal();}
    if(e.key==='Tab'){
      const controls=[...$('product-modal').querySelectorAll('button:not(:disabled),input:not(:disabled),textarea:not(:disabled),[tabindex="0"]')].filter(el=>el.getClientRects().length);
      if(!controls.length){e.preventDefault();return;}
      const first=controls[0],last=controls[controls.length-1],active=document.activeElement;
      if(e.shiftKey && (active===first || !controls.includes(active))){e.preventDefault();last.focus();}
      else if(!e.shiftKey && active===last){e.preventDefault();first.focus();}
    }
  });
  editorFields.forEach(name=>editor.elements[name].addEventListener('input',()=>editorError(name,'')));
  editor.elements.active.addEventListener('change',()=>editorError('price',''));
  editor.elements.description.addEventListener('input',descriptionCount);
  function renderPhotos(){
    $('editor-photo-count').textContent=photos.length+' / 6 photos';
    $('editor-upload').disabled=busy||photos.length>=6;
    $('add-image-link').disabled=busy||photos.length>=6;
    $('photo-preview').innerHTML=photos.length?photos.map((photo,i)=>{
      return '<div class="catalog-photo-tile"><img src="'+esc(photo.preview||photo.url)+'" alt="Photo '+(i+1)+'"><div class="catalog-photo-caption">'+(i===0?'Main photo':'Photo '+(i+1))+(photo.file?' · New':'')+'</div><div class="catalog-photo-controls"><button type="button" data-photo-up="'+i+'" aria-label="Move photo '+(i+1)+' earlier" '+(i===0||busy?'disabled':'')+'>←</button><button type="button" data-photo-down="'+i+'" aria-label="Move photo '+(i+1)+' later" '+(i===photos.length-1||busy?'disabled':'')+'>→</button><button type="button" class="photo-remove" data-photo-remove="'+i+'" aria-label="Remove photo '+(i+1)+'" '+(busy?'disabled':'')+'>×</button></div></div>';
    }).join(''):'<div class="catalog-empty-photos">No photos yet. Upload an image or add an HTTPS image link.</div>';
  }
  $('photo-preview').addEventListener('click',e=>{
    const remove=e.target.closest('[data-photo-remove]'), up=e.target.closest('[data-photo-up]'), down=e.target.closest('[data-photo-down]');
    const action=remove||up||down;
    if(busy||!action||action.disabled)return;
    let index=Number(remove?remove.dataset.photoRemove:up?up.dataset.photoUp:down.dataset.photoDown);
    if(!Number.isInteger(index)||index<0||index>=photos.length)return;
    if(remove){releasePhoto(photos.splice(index,1)[0]);photoFeedback('Photo removed.');}
    else if(up && index>0){[photos[index-1],photos[index]]=[photos[index],photos[index-1]];index--;photoFeedback('Photo moved earlier.');}
    else if(down && index<photos.length-1){[photos[index],photos[index+1]]=[photos[index+1],photos[index]];index++;photoFeedback('Photo moved later.');}
    renderPhotos();
    const next=$('photo-preview').querySelector('[data-photo-remove="'+Math.min(index,photos.length-1)+'"]');
    (next||$('editor-upload')).focus();
  });
  $('editor-upload').addEventListener('click',()=>{if(!busy)$('product-photos').click();});
  $('product-photos').addEventListener('change',e=>{
    if(busy)return;
    const files=Array.from(e.target.files||[]);photoFeedback('');
    if(photos.length+files.length>6){photoFeedback('Choose no more than six photos in total.');e.target.value='';return;}
    let invalid=false;
    for(const file of files){
      if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>5*1024*1024||file.size===0){invalid=true;continue;}
      photos.push({file,preview:URL.createObjectURL(file)});
    }
    e.target.value='';renderPhotos();
    if(invalid)photoFeedback('Some files were skipped. Use nonempty JPG, PNG or WebP files up to 5 MB each.');
  });
  $('add-image-link').addEventListener('click',()=>{
    if(busy)return;
    const input=$('image-link'),url=input.value.trim();
    let parsed;
    try{parsed=new URL(url);}catch{}
    if(!parsed||!url.startsWith('https://')||parsed.protocol!=='https:'||!parsed.hostname||parsed.username||parsed.password||url.length>500||/[\\<>]/.test(url)){photoFeedback('Enter a valid HTTPS image URL.');input.focus();return;}
    if(photos.length>=6){photoFeedback('Maximum six photos.');return;}
    if(photos.some(p=>p.url===url)){photoFeedback('That photo is already added.');return;}
    photos.push({url});input.value='';photoFeedback('Photo added.');renderPhotos();
  });
  $('image-link').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();$('add-image-link').click();}});
  function editorBusy(locked){
    busy=locked;
    $('product-modal').setAttribute('aria-busy',String(locked));
    editor.querySelectorAll('input,textarea,button').forEach(el=>el.disabled=locked);
    $('close-modal').disabled=locked;
    $('save-product').textContent=locked?'Saving…':'Save product';
    renderPhotos();
  }
  editor.addEventListener('submit',async e=>{
    e.preventDefault();if(busy)return;
    const f=editor.elements,priceText=f.price.value.trim(),price=priceText?Math.round(Number(priceText)*100):0;
    const stock=Number(f.stock.value),sku=f.sku.value.trim();
    const errors={
      name:f.name.value.trim().length<2?'Enter a product name with at least two characters.':'',
      category:!f.category.value.trim()?'Enter a category.':'',
      sku:sku&&!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(sku)?'Use letters, numbers, hyphens, periods or underscores.':'',
      price:f.price.validity.badInput||f.price.validity.stepMismatch||!Number.isInteger(price)||price<0||price>100000000?'Enter a valid price from $0 to $1,000,000.':f.active.checked&&!price?'Enter a price greater than zero before publishing.':'',
      stock:!f.stock.value.trim()||f.stock.validity.badInput||!Number.isInteger(stock)||stock<0||stock>10000000?'Enter a whole quantity from 0 to 10,000,000.':''
    };
    editorFields.forEach(name=>editorError(name,errors[name]));
    const first=editorFields.find(name=>errors[name]);
    if(first){editorStatus('Review the highlighted fields.','error');f[first].focus();return;}
    // Snapshot input before locking controls and uploading.
    const payload={name:f.name.value.trim(),category:f.category.value.trim(),sku,description:f.description.value.trim(),price_cents:price,stock,badge:f.badge.value.trim(),active:f.active.checked,featured:f.featured.checked,wholesale_available:f.wholesale_available.checked};
    const id=editingId;
    editorBusy(true);editorStatus('Saving product…','loading');photoFeedback('');
    try{
      const urls=[];
      for(const [i,photo] of photos.entries()){
        if(photo.file){
          editorStatus('Uploading photo '+(i+1)+' of '+photos.length+'…','loading');
          const fd=new FormData();fd.append('file',photo.file);
          const data=await api('/api/admin/upload-image',{method:'POST',body:fd,headers:{}});
          if(typeof data.url!=='string'||!data.url)throw new Error('Photo upload could not be confirmed.');
          releasePhoto(photo);photo.url=data.url;delete photo.file;delete photo.preview;
        }
        urls.push(photo.url);
      }
      payload.image_url=urls[0]||'';payload.additional_images=urls.slice(1);
      editorStatus('Saving product…','loading');
      await api(id?'/api/admin/products/'+id:'/api/admin/products',{method:id?'PATCH':'POST',body:JSON.stringify(payload)});
      editorBusy(false);closeModal();
      const refreshed=await loadProducts();
      if(refreshed)inventoryFeedback(id?'Product updated.':'Product added.','success');
      else inventoryFeedback('Product saved, but inventory could not refresh.','error');
      summary();
    }catch(err){editorStatus(err.message||'Unable to save the product.','error');}
    finally{if(busy)editorBusy(false);}
  });
  const settingsForm=$('store-settings-form');
  const settingsKeys=['contact_email','contact_phone','announcement','shipping_policy','return_policy','privacy_policy','terms_of_service','standard_shipping','express_shipping'];
  let settingsOriginal=null,settingsBusy=false,emailQueueBusy=false;
  const readSettings=()=>Object.fromEntries(settingsKeys.map(key=>[key,settingsForm.elements[key].value]));
  const settingsDirty=()=>settingsOriginal!==null&&JSON.stringify(readSettings())!==JSON.stringify(settingsOriginal);
  function settingsFeedback(message,state=''){
    const node=$('settings-status');node.textContent=message;node.dataset.state=state;
  }
  function settingsCounts(){
    for(const [key,max] of [['announcement',180],['shipping_policy',2500],['return_policy',2500],['privacy_policy',20000],['terms_of_service',20000]]){
      $('settings-'+key+'-count').textContent=settingsForm.elements[key].value.length.toLocaleString('en-US')+' / '+max.toLocaleString('en-US')+' characters';
    }
  }
  function settingsControls(){
    settingsKeys.forEach(key=>settingsForm.elements[key].disabled=settingsBusy||settingsOriginal===null);
    $('settings-save').disabled=settingsBusy||!settingsDirty();
    $('settings-discard').disabled=settingsBusy||!settingsDirty();
    $('settings-refresh').disabled=settingsBusy;
    settingsForm.setAttribute('aria-busy',String(settingsBusy));
  }
  function settingsError(key,message){
    settingsForm.elements[key].setAttribute('aria-invalid',String(Boolean(message)));
    $('settings-'+key+'-error').textContent=message;
  }
  const validatedSettings=['contact_email','contact_phone','standard_shipping','express_shipping'];
  function clearSettingsErrors(){validatedSettings.forEach(key=>settingsError(key,''));}
  function applySettings(data){
    for(const key of settingsKeys){
      if(key.endsWith('_shipping'))settingsForm.elements[key].value=(data[key+'_cents']/100).toFixed(2);
      else settingsForm.elements[key].value=data[key]||'';
    }
    settingsOriginal=readSettings();clearSettingsErrors();settingsCounts();
  }
  async function loadSettings(force=false){
    if(!settingsBusy&&(!settingsDirty()||force)){
      settingsBusy=true;settingsControls();settingsFeedback('Loading store settings…');
      try{
        const data=await api('/api/admin/settings');
        applySettings(data);settingsFeedback('Store settings up to date.','success');
      }catch(err){settingsFeedback('Unable to load settings. '+err.message,'error');}
      finally{settingsBusy=false;settingsControls();}
    }
    await loadEmailQueue();
  }
  const queueKinds={order_confirmation:'Order confirmation',shipping_update:'Shipping update',verify_email:'Email verification',email_verification:'Email verification',password_reset:'Password reset',newsletter_confirmation:'Newsletter confirmation',newsletter_welcome:'Newsletter welcome',wholesale_inquiry:'Wholesale inquiry',wholesale_reply:'Wholesale reply'};
  async function loadEmailQueue(){
    if(emailQueueBusy)return;
    emailQueueBusy=true;$('email-queue-refresh').disabled=true;
    const status=$('email-queue-status');status.textContent='Refreshing email queue…';status.dataset.state='';
    try{
      const records=await api('/api/admin/email-outbox');
      if(!Array.isArray(records))throw Error('Invalid queue response.');
      const pending=records.filter(x=>x.status==='pending').length,sent=records.filter(x=>x.status==='sent').length;
      $('email-queue-pending').textContent=String(pending);
      $('email-queue-sent').textContent=String(sent);
      $('email-queue-other').textContent=String(records.length-pending-sent);
      const area=$('email-queue-recent');area.replaceChildren();
      for(const entry of records.slice(0,6)){
        const row=document.createElement('div');row.className='tm-settings-email-row';
        const label=document.createElement('span');label.textContent=queueKinds[entry.kind]||String(entry.kind||'Notification').replaceAll('_',' ');
        const badge=document.createElement('span');badge.className='tm-settings-email-badge '+(entry.status==='sent'?'sent':entry.status==='pending'?'pending':'other');
        badge.textContent=entry.status==='sent'?'Sent':entry.status==='pending'?'Pending':String(entry.status||'Unknown');
        row.append(label,badge);area.append(row);
      }
      status.textContent=records.length?'Latest '+Math.min(6,records.length)+' of '+records.length+' loaded notifications.':'No email notifications recorded yet.';
    }catch(err){
      for(const key of ['pending','sent','other'])$('email-queue-'+key).textContent='—';
      $('email-queue-recent').replaceChildren();
      status.textContent='Unable to load the email queue. Refresh to try again.';status.dataset.state='error';
    }finally{emailQueueBusy=false;$('email-queue-refresh').disabled=false;}
  }
  settingsForm.addEventListener('input',event=>{
    if(validatedSettings.includes(event.target.name))settingsError(event.target.name,'');
    settingsCounts();settingsControls();
    if(!settingsBusy)settingsFeedback(settingsDirty()?'You have unsaved changes.':'No unsaved changes.');
  });
  $('settings-refresh').addEventListener('click',()=>{
    if(settingsDirty()&&!confirm('Reload saved settings and discard unsaved changes?'))return;
    loadSettings(true);
  });
  $('settings-discard').addEventListener('click',()=>{
    if(!settingsDirty()||settingsBusy||!confirm('Discard unsaved changes?'))return;
    for(const key of settingsKeys)settingsForm.elements[key].value=settingsOriginal[key];
    clearSettingsErrors();settingsCounts();settingsControls();settingsFeedback('Changes discarded.');
  });
  $('email-queue-refresh').addEventListener('click',loadEmailQueue);
  $('settings-open-orders').addEventListener('click',()=>navigation.querySelector('[data-tab="orders"]')?.click());
  settingsForm.addEventListener('submit',async e=>{
    e.preventDefault();if(settingsBusy||!settingsDirty())return;
    const data=readSettings(),errors={};
    data.contact_email=data.contact_email.trim();data.contact_phone=data.contact_phone.trim();
    if(data.contact_email&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(data.contact_email))errors.contact_email='Enter a valid email address.';
    if(!/^[+()0-9. -]{0,50}$/.test(data.contact_phone))errors.contact_phone='Use a valid business phone number.';
    for(const key of ['standard_shipping','express_shipping']){
      const field=settingsForm.elements[key],raw=data[key].trim(),amount=Number(raw);
      if(!raw||field.validity.badInput||field.validity.stepMismatch||!Number.isFinite(amount)||amount<0||amount>1000)errors[key]='Enter a shipping amount between $0 and $1,000 with up to two decimal places.';
      else data[key+'_cents']=Math.round(amount*100);
      delete data[key];
    }
    validatedSettings.forEach(key=>settingsError(key,errors[key]||''));
    const first=validatedSettings.find(key=>errors[key]);
    if(first){settingsFeedback('Review the highlighted fields.','error');settingsForm.elements[first].focus();return;}
    settingsBusy=true;settingsControls();settingsFeedback('Saving store settings…');
    try{
      const saved=await api('/api/admin/settings',{method:'PUT',body:JSON.stringify(data)});
      applySettings(saved);settingsFeedback('Store settings saved.','success');
    }catch(err){settingsFeedback(err.message||'Unable to save settings.','error');}
    finally{settingsBusy=false;settingsControls();}
  });
  settingsControls();
  let latestLaunch=null,launchBusy=false;
  function launchFeedback(id,message,state=''){
    const node=$(id);node.textContent=message;node.dataset.state=state;
  }
  function launchControls(){
    const data=latestLaunch,available=!!data&&!launchBusy;
    $('launch-refresh').disabled=launchBusy;
    $('launch-filter').disabled=!available;
    $('launch-stats').setAttribute('aria-busy',String(launchBusy));
    $('owner-review-list').querySelectorAll('input').forEach(input=>input.disabled=!available);
    $('owner-sales-confirm').disabled=!available||!data.can_enable_sales||data.owner_launch_approved;
    $('owner-sales-enable').disabled=!available||!data.can_enable_sales||data.owner_launch_approved||!$('owner-sales-confirm').checked;
    $('owner-sales-pause').disabled=!available||!data.owner_launch_approved;
  }
  function renderLaunchChecks(){
    if(!latestLaunch)return;
    const filter=$('launch-filter').value;
    const checks=latestLaunch.checks.filter(c=>filter==='all'||(filter==='ready'?c.status==='ready':c.status!=='ready'));
    const groups=[...new Set(checks.map(c=>c.group))];
    $('launch-checks').innerHTML=groups.length?groups.map(group=>
      '<section class="tm-launch-group"><h4>'+esc(group)+'</h4><div class="tm-launch-card-grid">'+checks.filter(c=>c.group===group).map(c=>
        '<article class="launch-check launch-'+esc(c.status)+'"><div class="launch-check-top"><span class="launch-status" aria-hidden="true">'+(c.status==='ready'?'✓':c.status==='review'?'!':'○')+'</span><span class="launch-status-text">'+(c.status==='ready'?'Configured / recorded':c.status==='review'?'Review needed':'Needs setup')+'</span></div><h5>'+esc(c.title)+'</h5><p>'+esc(c.note)+'</p></article>'
      ).join('')+'</div></section>'
    ).join(''):'<p class="tm-launch-empty">No checks match this filter.</p>';
  }
  function applyLaunch(data){
    if(!data||!Array.isArray(data.checks)||!Array.isArray(data.owner_tasks)||!Array.isArray(data.sales_blockers)||typeof data.can_enable_sales!=='boolean'||typeof data.sales_open!=='boolean'||typeof data.owner_launch_approved!=='boolean')throw Error('Invalid readiness response.');
    latestLaunch=data;
    $('owner-sales-confirm').checked=false;
    $('launch-count').textContent=data.sales_open?'Public checkout is open':data.owner_launch_approved?'Approval saved · checkout blocked':'Public checkout is closed';
    $('launch-system-count').textContent=data.ready_count+' / '+data.total_count;
    $('launch-owner-count').textContent=data.owner_confirmed_count+' / '+data.owner_total_count;
    $('launch-blocker-count').textContent=String(data.sales_blockers.length);
    const checkout=$('owner-sales-state');
    checkout.textContent=data.sales_open?'OPEN · Real customer checkout is enabled.':data.owner_launch_approved?'BLOCKED · Owner approval is saved, but server requirements prevent checkout.':'CLOSED · Owner approval is required before accepting real customer orders.';
    checkout.dataset.state=data.sales_open?'open':data.owner_launch_approved?'blocked':'closed';
    $('owner-sales-blockers').innerHTML=data.sales_blockers.length?'<strong>'+data.sales_blockers.length+' checkout requirement(s) remaining</strong><ul>'+data.sales_blockers.map(msg=>'<li>'+esc(msg)+'</li>').join('')+'</ul>':'<p>All current server-required prerequisites are satisfied. '+(data.sales_open?'Checkout is already open.':'Review the final approval before opening checkout.')+'</p>';
    $('owner-review-progress').textContent=data.owner_confirmed_count+' / '+data.owner_total_count+' confirmed';
    $('owner-review-list').innerHTML=data.owner_tasks.map(t=>
      '<label class="owner-review-item'+(t.confirmed?' owner-review-complete':'')+'"><input type="checkbox" data-review-key="'+esc(t.key)+'" '+(t.confirmed?'checked':'')+'><span class="owner-review-item-content"><strong>'+esc(t.title)+'</strong><small>'+esc(t.note)+'</small><span class="owner-review-proof">'+(t.confirmed?'Confirmed by admin'+(t.confirmed_at?' · '+esc(t.confirmed_at.slice(0,10)):''):'Owner review pending')+(t.required?' · Required for checkout':' · Additional review')+'</span></span></label>'
    ).join('');
    renderLaunchChecks();launchControls();
  }
  function launchUnavailable(message){
    latestLaunch=null;
    $('owner-sales-confirm').checked=false;
    $('launch-count').textContent='Readiness status unavailable';
    for(const id of ['launch-system-count','launch-owner-count','launch-blocker-count'])$(id).textContent='—';
    $('owner-sales-state').textContent='UNKNOWN · Refresh before changing checkout approval.';
    $('owner-sales-state').dataset.state='unknown';
    $('owner-sales-blockers').textContent=message;
    $('owner-review-progress').textContent='Unavailable';
    $('owner-review-list').textContent='Refresh to reload saved owner confirmations.';
    $('launch-checks').textContent='Unable to verify current checks.';
    launchControls();
  }
  async function loadLaunchReadiness(){
    if(launchBusy)return;
    launchBusy=true;latestLaunch=null;$('owner-sales-confirm').checked=false;launchControls();
    $('launch-count').textContent='Checking configuration…';
    $('owner-sales-state').textContent='Checking current checkout status…';$('owner-sales-state').dataset.state='unknown';
    try{applyLaunch(await api('/api/admin/launch-readiness'));}
    catch(err){launchUnavailable('Unable to load launch readiness. Refresh checks to try again.');}
    finally{launchBusy=false;launchControls();}
  }
  $('launch-filter').addEventListener('change',renderLaunchChecks);
  $('owner-review-list').addEventListener('change',async e=>{
    const input=e.target.closest('[data-review-key]');
    if(!input||launchBusy||!latestLaunch)return;
    const task=latestLaunch.owner_tasks.find(t=>t.key===input.dataset.reviewKey);
    if(!task)return;
    const confirmed=input.checked;
    if(!confirmed&&task.required&&latestLaunch.sales_open&&!confirm('Removing this required confirmation may close public checkout. Continue?')){input.checked=true;return;}
    launchBusy=true;launchControls();launchFeedback('owner-review-feedback','Saving owner confirmation…');
    try{
      applyLaunch(await api('/api/admin/launch-review',{method:'POST',body:JSON.stringify({key:task.key,confirmed})}));
      launchFeedback('owner-review-feedback','Owner checklist saved.','success');
    }catch(err){
      launchUnavailable('Refresh to confirm whether the owner review was saved.');
      launchFeedback('owner-review-feedback',err.message||'Unable to confirm the save.','error');
    }finally{launchBusy=false;launchControls();}
  });
  $('owner-sales-confirm').addEventListener('change',launchControls);
  async function setOwnerSales(enabled){
    if(launchBusy||!latestLaunch)return;
    if(enabled&&(!latestLaunch.can_enable_sales||latestLaunch.owner_launch_approved||!$('owner-sales-confirm').checked))return;
    if(!enabled&&!latestLaunch.owner_launch_approved)return;
    if(!confirm(enabled?'Open public checkout for real customer orders?':'Pause public checkout and remove owner approval?'))return;
    launchBusy=true;launchControls();launchFeedback('owner-sales-feedback',enabled?'Saving owner approval…':'Pausing checkout…');
    try{
      const data=await api('/api/admin/sales',{method:'POST',body:JSON.stringify({enabled,acknowledged:enabled&&$('owner-sales-confirm').checked})});
      applyLaunch(data);
      launchFeedback('owner-sales-feedback',enabled?(data.sales_open?'Public checkout is open.':'Owner approval saved, but server requirements still block checkout.'):(data.sales_open?'Checkout still reports open. Refresh and review the status.':'Public checkout is paused.'),!enabled&&data.sales_open?'error':'success');
    }catch(err){
      launchUnavailable('Refresh to confirm the current checkout status. No result can be assumed.');
      launchFeedback('owner-sales-feedback',err.message||'Unable to verify the change.','error');
    }finally{launchBusy=false;launchControls();}
  }
  $('owner-sales-enable').addEventListener('click',()=>setOwnerSales(true));
  $('owner-sales-pause').addEventListener('click',()=>setOwnerSales(false));
  $('launch-refresh').addEventListener('click',loadLaunchReadiness);
  launchControls();
  $('refresh-orders').addEventListener('click',loadOrders);
  $('logout').addEventListener('click',async()=>{
    const button = $('logout'), feedback = $('admin-logout-feedback');
    if (button.disabled) return;
    button.disabled = true; feedback.textContent = 'Signing out…';
    try { await api('/api/admin/logout',{method:'POST'}); location.reload(); }
    catch { feedback.textContent = 'Could not sign out. Please try again.'; button.disabled = false; }
  });
  summary();
})();
