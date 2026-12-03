(() => {
  'use strict';
  const products = Array.isArray(window.ODJ_PRODUCTS) ? window.ODJ_PRODUCTS : [];
  const currencyFormatter = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
  const money = cents => currencyFormatter.format(cents / 100);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const byId = id => document.getElementById(id);
  const productsById = new Map(products.map(p=>[p.id,p]));
  const productById = id => productsById.get(Number(id));
  let category = 'all';
  let searchTerm = '';
  const searchableText = new Map(products.map(p=>[p.id,[p.name,p.category,p.description].map(v=>String(v||'')).join(' ').toLocaleLowerCase()]));
  let gridTimer;
  let renderedGridKey = null;
  let curatedIds = null;
  const toast = text => window.TrueMeritBag.toast(text);
  const add = id => window.TrueMeritBag.add(id);
  function productCard(p){
    const sold=p.stock===0;
    return `<article class="product-card" data-product-id="${p.id}"><div class="product-image"><a class="product-image-link" href="/products/${p.id}" aria-label="View details for ${esc(p.name)}"><img src="${esc(p.image_url||'/static/images/default.svg')}" alt="${esc(p.name)}" loading="lazy" decoding="async"><span class="product-badge">${esc(p.badge||(p.featured?'FEATURED ITEM':'EVERYDAY ESSENTIAL'))}</span></a><button type="button" class="product-quick-add tm-favorite-heart" data-favorite="${p.id}" aria-label="Save ${esc(p.name)} to favorites" aria-pressed="false" title="Save to favorites"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M20.8 4.8a5.6 5.6 0 0 0-7.9 0L12 5.7l-.9-.9a5.6 5.6 0 0 0-7.9 7.9L12 21l8.8-8.3a5.6 5.6 0 0 0 0-7.9Z"/></svg></button></div><div class="product-info"><span class="product-category">${esc(p.category)}</span><div class="product-name-row"><h3><a class="product-title-link" href="/products/${p.id}">${esc(p.name)}</a></h3><strong>${money(p.price_cents)}</strong></div><p>${esc(p.description)}</p>${p.is_bundle&&p.save_cents>0?`<div class="v72-card-save">Bundle savings ${money(p.save_cents)} vs individual items</div>`:''}<div class="product-card-actions"><a class="product-view-link" href="/products/${p.id}">View details</a><button class="add-button" data-add="${p.id}" ${sold?'disabled':''} aria-label="${sold?'Sold out: ':'Add to bag: '}${esc(p.name)}">${sold?'Sold out':'Add to bag'}</button></div></div></article>`;
  }
  function renderProducts(){
    clearTimeout(gridTimer);
    const words=searchTerm.split(/\s+/).filter(Boolean);
    let list=products.filter(p=>(!curatedIds || curatedIds.has(p.id)) && (category==='all'||p.category===category)&&words.every(word=>searchableText.get(p.id).includes(word)));
    const sort=byId('sort-select').value;
    if(sort==='low')list.sort((a,b)=>a.price_cents-b.price_cents);
    if(sort==='high')list.sort((a,b)=>b.price_cents-a.price_cents);
    if(sort==='name')list.sort((a,b)=>a.name.localeCompare(b.name));
    if(sort==='featured')list.sort((a,b)=>Number(b.featured)-Number(a.featured));
    byId('product-results').textContent=`${list.length} product${list.length===1?'':'s'}`;
    const gridKey=list.map(p=>p.id).join(',');
    if(gridKey!==renderedGridKey){
      byId('product-grid').innerHTML=list.map(productCard).join('');
      renderedGridKey=gridKey;
      paintFavoriteButtons();
    }
    byId('no-results').hidden=!!list.length;
  }
  // Favorites are attached to the customer's account, not to this browser.
  const savedFavorites = new Set();
  let favoriteLoad = null;
  function paintFavoriteButtons(){
    document.querySelectorAll('#product-grid [data-favorite]').forEach(button=>{
      const id=Number(button.dataset.favorite);
      const product=productById(id);
      const saved=savedFavorites.has(id);
      button.classList.toggle('is-saved',saved);
      button.setAttribute('aria-pressed',String(saved));
      button.setAttribute('aria-label',(saved?'Remove ':'Save ')+(product?.name||'product')+(saved?' from favorites':' to favorites'));
      button.title=saved?'Remove from favorites':'Save to favorites';
    });
  }
  function loadFavorites(){
    if(!window.ODJ_CUSTOMER?.signedIn)return Promise.resolve();
    if(!favoriteLoad){
      favoriteLoad=fetch('/api/account/favorites',{credentials:'same-origin'}).then(async response=>{
        if(response.status===401){location.assign('/account');throw Error('Please sign in to save favorites.');}
        if(!response.ok)throw Error('Could not load your favorites.');
        const data=await response.json();
        savedFavorites.clear();
        (data.items||[]).forEach(item=>savedFavorites.add(Number(item.id)));
        paintFavoriteButtons();
      }).catch(error=>{favoriteLoad=null;throw error;});
    }
    return favoriteLoad;
  }
  async function saveFavorite(button){
    if(!window.ODJ_CUSTOMER?.signedIn){location.assign('/account');return;}
    button.disabled=true;
    try{
      await loadFavorites();
      const id=Number(button.dataset.favorite);
      const saved=savedFavorites.has(id);
      const res=await fetch('/api/account/favorites/'+encodeURIComponent(id),{
        method:saved?'DELETE':'POST',
        credentials:'same-origin'
      });
      if(res.status===401){location.assign('/account');return;}
      if(!res.ok)throw Error('Could not update favorites.');
      if(saved)savedFavorites.delete(id);
      else savedFavorites.add(id);
      paintFavoriteButtons();
      toast(saved?'Removed from your favorites.':'Saved to your favorites.');
    }catch(err){toast(err.message);}
    finally{button.disabled=false;}
  }
  // Populate saved states on load and after any catalog filter or sort.
  loadFavorites().catch(()=>{});
  byId('product-grid').addEventListener('click',e=>{
    const favoriteButton=e.target.closest('[data-favorite]');
    if(favoriteButton){saveFavorite(favoriteButton);return;}
    const addButton=e.target.closest('[data-add]');
    if(addButton){add(addButton.dataset.add);return;}
    // Image, title and 'View details' are real links. Clicking card whitespace also opens details.
    if(e.target.closest('a'))return;
    const card=e.target.closest('.product-card');
    if(card)window.location.assign(`/products/${card.dataset.productId}`);
  });
  function markCategoryButtons(){
    document.querySelectorAll('.filter').forEach(button=>{
      const selected=button.dataset.category===category;
      button.classList.toggle('active',selected);
      button.setAttribute('aria-pressed',String(selected));
    });
  }
  function resetCurated(){curatedIds=null;byId('merch-filter-status').hidden=true;}
  document.querySelectorAll('[data-merch-ids]').forEach(link=>link.addEventListener('click',()=>{
    curatedIds=new Set((link.dataset.merchIds||'').split(',').map(Number).filter(Number.isInteger));
    category='all';searchTerm='';byId('quick-search').value='';
    markCategoryButtons();
    byId('merch-filter-label').textContent=`Showing ${link.dataset.merchTitle || 'collection'} products`;
    byId('merch-filter-status').hidden=false;
    hideSuggestions();renderProducts();
  }));
  byId('clear-merch-filter').addEventListener('click',()=>{resetCurated();renderProducts();});
  byId('filters').addEventListener('click',e=>{const b=e.target.closest('[data-category]');if(!b)return;resetCurated();category=b.dataset.category;markCategoryButtons();renderProducts();});
  byId('sort-select').addEventListener('change',renderProducts);
  function showAllProducts(){
    resetCurated();category='all';searchTerm='';byId('quick-search').value='';
    markCategoryButtons();
    hideSuggestions();renderProducts();
  }
  byId('reset-filter').addEventListener('click',showAllProducts);
  document.querySelectorAll('[data-merch-all]').forEach(link=>link.addEventListener('click',showAllProducts));
  // V6.1: live suggestions from the same public, published catalog as the storefront.
  // No admin, draft, or hidden products are ever passed to this search component.
  const searchInput = byId('quick-search');
  const searchShell = byId('header-search');
  const searchPanel = byId('search-suggestions');
  const suggestionList = byId('search-suggestions-list');
  const searchTrigger = byId('search-trigger');
  const searchIndex = products.map(p => ({product:p, name:String(p.name||'').toLocaleLowerCase(), text:searchableText.get(p.id)}));
  const popularSuggestions = [...products].sort((a,b)=>Number(b.featured)-Number(a.featured)).slice(0,4);
  let suggestions = [];
  let lastSuggestionQuery = null;
  let selectedSuggestion = -1;
  let searchOpen = false;
  function matchingProducts(value){
    const q = value.trim().toLocaleLowerCase();
    if (!q) return popularSuggestions;
    const words = q.split(/\s+/).filter(Boolean);
    const score = name=>name===q?0:name.startsWith(q)?1:name.includes(q)?2:3;
    return searchIndex.filter(item=>words.every(word=>item.text.includes(word)))
      .sort((a,b)=>score(a.name)-score(b.name)||Number(b.product.featured)-Number(a.product.featured)||a.name.localeCompare(b.name))
      .slice(0,6).map(item=>item.product);
  }
  function setSearchActive(index){
    selectedSuggestion=index;
    suggestionList.querySelectorAll('[role="option"]').forEach((row,i)=> {
      row.classList.toggle('selected',i===index);
      row.setAttribute('aria-selected',i===index?'true':'false');
    });
    if(index>=0) {
      searchInput.setAttribute('aria-activedescendant',`suggestion-${index}`);
      const row=byId(`suggestion-${index}`);
      if(row) row.scrollIntoView({block:'nearest',inline:'nearest'});
    }
    else searchInput.removeAttribute('aria-activedescendant');
  }
  function hideSuggestions(){
    searchOpen=false;
    searchPanel.hidden=true;
    searchInput.setAttribute('aria-expanded','false');
    setSearchActive(-1);
  }
  function closeSearch(restoreFocus=false){
    hideSuggestions();
    searchShell.classList.remove('open');
    searchTrigger.setAttribute('aria-expanded','false');
    if(restoreFocus) searchTrigger.focus({preventScroll:true});
  }
  function renderSuggestions(){
    const q=searchInput.value.trim();
    const normalized=q.toLocaleLowerCase();
    if(normalized!==lastSuggestionQuery){
    lastSuggestionQuery=normalized;
    suggestions=matchingProducts(q);
    byId('suggestion-heading').textContent=q?'MATCHING ESSENTIALS':'POPULAR ESSENTIALS';
    suggestionList.innerHTML=suggestions.length?suggestions.map((p,i)=>`<a id="suggestion-${i}" role="option" tabindex="-1" aria-selected="false" class="suggestion-row" href="/products/${p.id}">
      <img src="${esc(p.image_url && /^(\/static\/|\/media\/|https:\/\/)/.test(p.image_url)?p.image_url:'/static/images/default.svg')}" alt="" width="52" height="54" loading="lazy" decoding="async">
      <span class="suggestion-copy"><strong>${esc(p.name)}</strong><small>${esc(p.category)}${p.stock<=0?' · Sold out':''}</small></span>
      <span class="suggestion-price">${money(p.price_cents)}</span>
    </a>`).join(''):'<div class="suggestion-empty">No matching products. Try a different search.</div>';
    byId('suggestion-view-all').hidden=!q||!suggestions.length;
    }
    searchOpen=true;
    searchPanel.hidden=false;
    searchInput.setAttribute('aria-expanded','true');
    setSearchActive(-1);
  }
  function applySearch(){
    resetCurated();
    searchTerm=searchInput.value.trim().toLocaleLowerCase();
    category='all';
    markCategoryButtons();
    renderProducts();
    closeSearch();
    byId('shop-title').focus({preventScroll:true});
    byId('shop').scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
  }
  searchInput.addEventListener('focus', renderSuggestions);
  searchInput.addEventListener('click',()=>{if(!searchOpen)renderSuggestions();});
  searchInput.addEventListener('input', () => {
    resetCurated();
    searchTerm=searchInput.value.trim().toLocaleLowerCase();
    category='all';
    markCategoryButtons();
    renderSuggestions();
    // Keep suggestions immediate; coalesce expensive catalog redraws while typing.
    clearTimeout(gridTimer);
    gridTimer=setTimeout(renderProducts,120);
  });
  searchInput.addEventListener('keydown', event => {
    if(event.key==='Escape'){
      closeSearch(true);
      event.preventDefault();
    } else if(event.key==='ArrowDown' || event.key==='ArrowUp'){
      if(!searchOpen) renderSuggestions();
      if(suggestions.length) {
        const step=event.key==='ArrowDown'?1:-1;
        const next=selectedSuggestion<0?(step===1?0:suggestions.length-1):(selectedSuggestion+step+suggestions.length)%suggestions.length;
        setSearchActive(next);
      }
      event.preventDefault();
    } else if(event.key==='Enter'){
      event.preventDefault();
      if(selectedSuggestion>=0 && suggestions[selectedSuggestion]) {
        const id=suggestions[selectedSuggestion].id;
        closeSearch();
        window.location.assign(`/products/${id}`);
      }
      else applySearch();
    }
  });
  searchTrigger.addEventListener('click',()=> {
    if(searchShell.classList.contains('open')){closeSearch(true);return;}
    searchShell.classList.add('open');
    searchTrigger.setAttribute('aria-expanded','true');
    searchInput.focus({preventScroll:true});
    if(!searchOpen)renderSuggestions();
  });
  suggestionList.addEventListener('click',event=>{
    const row=event.target.closest('a.suggestion-row');
    if(!row||event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    // Keep native link navigation (including the entire product row) intact.
    closeSearch();
  });
  searchShell.addEventListener('focusout',event=>{
    if(event.relatedTarget&&!searchShell.contains(event.relatedTarget)&&!searchTrigger.contains(event.relatedTarget))closeSearch();
  });
  searchShell.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!event.defaultPrevented){event.preventDefault();closeSearch(true);}
  });
  byId('suggestion-view-all').addEventListener('click',applySearch);
  document.addEventListener('pointerdown',event=> {
    if(!searchShell.contains(event.target) && !searchTrigger.contains(event.target)) closeSearch();
  });
  const newsForm = byId('newsletter-form');
  if (newsForm) {
    const email = byId('newsletter-email'), consent = byId('newsletter-consent');
    const button = byId('newsletter-submit'), status = byId('newsletter-feedback');
    let subscribing = false;
    function fieldError(field, copy) {
      field.setAttribute('aria-invalid', String(Boolean(copy)));
      byId(field.id + '-error').textContent = copy;
    }
    function message(copy, state = '') {
      status.textContent = copy;
      status.dataset.state = state;
    }
    email.addEventListener('input', () => fieldError(email, ''));
    consent.addEventListener('change', () => fieldError(consent, ''));
    newsForm.addEventListener('submit', async event => {
      event.preventDefault();
      if (subscribing) return;
      const address = email.value.trim();
      const emailError = !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address) || address.length > 255 ? 'Enter a valid email address.' : '';
      const consentError = consent.checked ? '' : 'Check the box if you want to receive marketing emails.';
      fieldError(email, emailError); fieldError(consent, consentError); message('');
      if (emailError || consentError) { (emailError ? email : consent).focus(); return; }
      subscribing = true;
      button.disabled = true; email.readOnly = true; consent.disabled = true;
      button.textContent = 'Submitting…';
      newsForm.setAttribute('aria-busy', 'true');
      message('Submitting your request…', 'loading');
      try {
        const response = await fetch('/api/newsletter/subscribe', {method:'POST', credentials:'same-origin',
          headers:{'Content-Type':'application/json'}, body:JSON.stringify({email:address, consent:true})});
        if (!response.ok) {
          message(response.status === 429 ? 'Too many requests. Please try again later.' : 'Unable to submit your request right now. Please try again.', 'error');
          return;
        }
        const data = await response.json();
        if (data.ok !== true) throw Error('Unconfirmed request');
        message('Request received. If confirmation is needed, check your inbox or spam folder when email delivery is active. Marketing emails require your confirmation.', 'success');
        newsForm.reset();
        window.odjTrack?.('newsletter_signup');
      } catch {
        message('We could not confirm your request. Please try again.', 'error');
      } finally {
        subscribing = false;
        button.disabled = false; email.readOnly = false; consent.disabled = false;
        button.textContent = 'Join TrueMerit updates';
        newsForm.setAttribute('aria-busy', 'false');
      }
    });
  }
  byId('copyright-year').textContent=new Date().getFullYear();
  window.odjTrack?.('page_view');
  if(new URLSearchParams(location.search).has('checkout_cancelled'))toast('Checkout cancelled. Your bag is still here.');
})();
