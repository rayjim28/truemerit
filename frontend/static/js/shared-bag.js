(() => {
  'use strict';
  const byId=id=>document.getElementById(id);
  const drawer=byId('cart-drawer');
  if(!drawer)return;
  const triggers=[...document.querySelectorAll('[data-open-bag],#cart-trigger')];
  const currencyFormatter=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
  const money=cents=>currencyFormatter.format(cents/100);
  const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const key='odj-cart-v1';
  let productsById=new Map((Array.isArray(window.ODJ_PRODUCTS)?window.ODJ_PRODUCTS:[]).map(p=>[p.id,p]));
  const productById=id=>productsById.get(Number(id));
  let cart={}, storageError=false, contextReady=Array.isArray(window.ODJ_PRODUCTS), loading=false;
  let generation=0;
  let toastTimeout,cartReturnFocus,cartBodyOverflow='',cartBackground=[];
  function readCart(){
    try{
      const saved=JSON.parse(localStorage.getItem(key)||'{}');
      if(!saved||typeof saved!=='object'||Array.isArray(saved))throw Error('Invalid bag');
      cart=Object.fromEntries(Object.entries(saved).filter(([id,qty])=>/^-?\d+$/.test(id)&&Number.isSafeInteger(Number(id))&&Number(id)!==0&&Number.isSafeInteger(Number(qty))&&Number(qty)>0).map(([id,qty])=>[id,Number(qty)]));
      storageError=false;
    }catch{storageError=true;}
  }
  function syncExpanded(open){triggers.forEach(trigger=>trigger.setAttribute('aria-expanded',String(open)));}
  async function loadContext(run){
    if(Array.isArray(window.ODJ_PRODUCTS))return true;
    const response=await fetch('/api/bag/context',{credentials:'same-origin',cache:'no-store'});
    if(!response.ok)throw Error('Could not load your bag.');
    const data=await response.json();
    if(!Array.isArray(data.products)||typeof data.checkout_open!=='boolean'||typeof data.guest_checkout_enabled!=='boolean'||typeof data.signed_in!=='boolean')throw Error('Unexpected bag response.');
    if(run!==generation)return false;
    productsById=new Map(data.products.map(p=>[p.id,p]));
    window.ODJ_CHECKOUT_OPEN=data.checkout_open;
    window.ODJ_GUEST_CHECKOUT_ENABLED=data.guest_checkout_enabled;
    window.ODJ_CUSTOMER={signedIn:data.signed_in};
    contextReady=true;
    return true;
  }
  function refresh(){readCart();updateCounters();if(drawer.classList.contains('open')&&contextReady&&!loading){if(storageError)showLoadError('Your saved bag could not be read.');else renderDrawer();}}
  function save() { try { localStorage.setItem(key, JSON.stringify(cart)); updateCounters(); document.dispatchEvent(new CustomEvent('truemerit:bag-changed',{detail:{source:'shared-bag'}})); return true; } catch { readCart(); toast('Your browser could not save the bag. Please try again.'); return false; } }
  function validLines(){
    return Object.entries(cart).map(([id,qty]) => ({product:productById(id),qty:Number(qty)}))
      .filter(({product,qty}) => product && Number.isInteger(qty) && qty > 0);
  }
  function updateCounters(){
    const count = Object.values(cart).reduce((sum,qty)=>sum+qty,0);
    document.querySelectorAll('[data-bag-count],#cart-count,#detail-bag-count').forEach(el=>el.textContent=count);
    byId('drawer-count').textContent=`(${count})`;
  }
  function toast(text){ const el=byId('toast');el.textContent=text;el.classList.add('show');clearTimeout(toastTimeout);toastTimeout=setTimeout(()=>el.classList.remove('show'),2700); }
  function add(id){
    readCart();if(storageError){toast('Your saved bag could not be read.');return;}
    const p=productById(id);if(!p||p.stock<=0){toast('This item is currently out of stock.');return;}
    const current=Number(cart[p.id]||0);
    if(current>=Math.min(p.stock,30)){toast('You have the maximum available quantity.');return;}
    cart[p.id]=current+1;if(!save())return;window.odjTrack?.('add_to_cart',p.id);toast(`${p.name} added to bag`);
  }
  function changeQty(id,step){
    const p=productById(id);if(!p)return;
    let next=Number(cart[id]||0)+step;
    if(step>0 && next>Math.min(p.stock,30)){toast('No more stock is currently available.');return;}
    if(next<=0) delete cart[id];else cart[id]=next;
    if(!save())return;renderDrawer();
    announceCart(next>0 ? `${p.name}: ${next} in your bag.` : `${p.name} removed from your bag.`);
  }
  function announceCart(message){
    byId('cart-status').textContent=`${message} Subtotal ${byId('cart-subtotal').textContent}.`;
  }
  function restoreCartControl(control){
    if(!control)return;
    const row=byId('drawer-items').querySelector(`[data-cart-id="${control.id}"]`);
    const matching=row?.querySelector(control.step ? `[data-step="${control.step}"]` : '[data-remove]');
    const fallback=row?.querySelector('button:not(:disabled)') || byId('drawer-items').querySelector('button:not(:disabled)') || byId('close-cart');
    (matching && !matching.disabled ? matching : fallback).focus({preventScroll:true});
  }
  function renderDrawer(){
    const active=document.activeElement;
    const focusedControl=byId('drawer-items').contains(active) && active.closest('[data-cart-id]') ? {id:active.closest('[data-cart-id]').dataset.cartId,step:active.dataset.step} : null;
    const lines=validLines();
    const missingIds=Object.keys(cart).filter(id=>!productById(id));
    const stockIssue=missingIds.length>0||lines.some(({product,qty})=>qty>product.stock||qty>30);
    const total=lines.reduce((sum,l)=>sum+l.qty*l.product.price_cents,0);
    byId('cart-subtotal').textContent=money(total);
    byId('drawer-bottom-note').textContent = window.ODJ_CHECKOUT_OPEN === false ? 'Online orders are not available yet.' : 'Shipping and applicable tax calculated at checkout.';
    if (window.ODJ_PUBLIC_PREVIEW === true || window.ODJ_CHECKOUT_OPEN === false) {
      byId('checkout-button').disabled = true;
      byId('checkout-message').textContent = 'Ordering will open soon. No purchases are being accepted.';
      byId('checkout-button').textContent = 'Checkout coming soon';
    } else {
      byId('checkout-button').disabled=!lines.length || stockIssue;
      byId('checkout-message').textContent=stockIssue ? 'Update the highlighted items before continuing.' : '';
      byId('checkout-button').innerHTML = (window.ODJ_GUEST_CHECKOUT_ENABLED || (window.ODJ_CUSTOMER && window.ODJ_CUSTOMER.signedIn)) ? 'Review checkout <span class="checkout-arrow" aria-hidden="true"><svg class="tm-arrow-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 19 19 5M9 5h10v10"/></svg></span>' : 'Sign in to checkout <span class="checkout-arrow" aria-hidden="true"><svg class="tm-arrow-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 19 19 5M9 5h10v10"/></svg></span>';
    }
    if(!lines.length&&!missingIds.length){byId('drawer-items').innerHTML='<div class="cart-empty"><div class="cart-empty-icon" aria-hidden="true"><svg viewBox="0 0 24 24" width="38" height="38" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 7h12l1.3 13H4.7L6 7Z"/><path d="M9 9V6a3 3 0 0 1 6 0v3"/></svg></div><h3>Your bag is feeling empty.</h3><p>Find dependable cleaning essentials for your home or business.</p><button class="cart-empty-shop-link" type="button">Explore cleaning supplies <span aria-hidden="true"><svg class="tm-arrow-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 19 19 5M9 5h10v10"/></svg></span></button></div>';restoreCartControl(focusedControl);return;}
    byId('drawer-items').innerHTML=lines.map(({product:p,qty})=>`<div class="cart-line${qty>p.stock?' has-stock-issue':''}" data-cart-id="${p.id}">
      <img alt="${esc(p.name)}" src="${esc(p.image_url||'/static/images/default.svg')}" width="88" height="100">
      <div class="cart-line-body"><strong><a href="/products/${p.id}">${esc(p.name)}</a></strong><small>${esc(p.category)}</small>
      <div class="cart-line-prices"><span class="cart-unit-price">${money(p.price_cents)} each</span><span class="cart-line-price" aria-label="Item total ${money(p.price_cents*qty)}">${money(p.price_cents*qty)}</span></div>
      <div class="qty-row"><div class="quantity-controls" role="group" aria-label="${esc(p.name)} quantity"><button type="button" data-qty="${p.id}" data-step="-1" aria-label="Remove one ${esc(p.name)}">−</button><span aria-label="${qty} in your bag">${qty}</span><button type="button" data-qty="${p.id}" data-step="1" aria-label="Add one ${esc(p.name)}" ${qty>=Math.min(p.stock,30)?'disabled':''}>+</button></div><button type="button" class="remove-line" data-remove="${p.id}" aria-label="Remove ${esc(p.name)} from your bag">Remove</button></div>
      ${p.stock<=0?'<p class="cart-stock-note">Out of stock. Please remove this item.</p>':qty>p.stock?`<p class="cart-stock-note">Only ${p.stock} available. Reduce your quantity to continue.</p>`:qty===p.stock?'<p class="cart-stock-note cart-stock-limit">Maximum available quantity in your bag.</p>':''}</div></div>`).join('')+missingIds.map(id=>`<div class="cart-line has-stock-issue" data-cart-id="${esc(id)}"><div class="cart-line-body"><strong>Unavailable item</strong><p class="cart-stock-note">This item is no longer in the catalog. Remove it before checkout.</p><button type="button" class="remove-line" data-remove="${esc(id)}">Remove</button></div></div>`).join('');
    restoreCartControl(focusedControl);
  }
  async function openCart(event){
    if(event?.preventDefault)event.preventDefault();
    if(byId('cart-drawer').classList.contains('open'))return;
    const run=++generation;
    cartReturnFocus=event?.currentTarget||document.activeElement;
    cartBodyOverflow=document.body.style.overflow;
    readCart();updateCounters();
    byId('drawer-backdrop').hidden=false;
    byId('cart-drawer').inert=false;
    byId('cart-drawer').classList.add('open');
    byId('cart-drawer').setAttribute('aria-hidden','false');
    syncExpanded(true);
    document.body.style.overflow='hidden';
    byId('close-cart').focus({preventScroll:true});
    cartBackground=Array.from(document.querySelectorAll('body > main, body > header, body > footer, body > .announcement, body > .v6-announcement')).filter(node=>!node.inert);
    cartBackground.forEach(node=>{node.inert=true;});
    if(storageError){showLoadError('Your saved bag could not be read. Check browser storage and try again.');return;}
    if(Array.isArray(window.ODJ_PRODUCTS)){renderDrawer();return;}
    loading=true;contextReady=false;
    byId('drawer-items').textContent='Loading your shopping bag…';
    byId('cart-status').textContent='Loading your shopping bag…';
    byId('checkout-button').disabled=true;byId('checkout-message').textContent='';
    try{if(await loadContext(run)&&run===generation&&drawer.classList.contains('open')){readCart();if(storageError)showLoadError('Your saved bag could not be read.');else renderDrawer();}}
    catch{if(run===generation&&drawer.classList.contains('open'))showLoadError('Unable to load your shopping bag. Check your connection and try again.');}
    finally{if(run===generation)loading=false;}
  }
  function showLoadError(message){
    byId('drawer-items').replaceChildren();
    const p=document.createElement('p');p.textContent=message;p.setAttribute('role','alert');
    const retry=document.createElement('button');retry.type='button';retry.className='cart-empty-shop-link';retry.textContent='Try again';
    retry.addEventListener('click',event=>{event.stopPropagation();closeCart();openCart();});
    byId('drawer-items').append(p,retry);byId('checkout-button').disabled=true;
    byId('checkout-message').textContent=message;
  }
  function closeCart(){
    if(!byId('cart-drawer').classList.contains('open'))return;
    generation++;loading=false;
    byId('cart-drawer').classList.remove('open');
    byId('drawer-backdrop').hidden=true;
    cartBackground.forEach(node=>{node.inert=false;});
    cartBackground=[];
    document.body.style.overflow=cartBodyOverflow;
    (cartReturnFocus?.isConnected && cartReturnFocus!==document.body ? cartReturnFocus : triggers[0])?.focus({preventScroll:true});
    byId('cart-drawer').inert=true;
    byId('cart-drawer').setAttribute('aria-hidden','true');
    syncExpanded(false);
  }
  triggers.forEach(trigger=>trigger.addEventListener('click',openCart));
  byId('close-cart').addEventListener('click',closeCart);
  byId('drawer-backdrop').addEventListener('click',closeCart);
  window.addEventListener('keydown',e=>{
    const drawer=byId('cart-drawer');
    if(!drawer.classList.contains('open'))return;
    if(e.key==='Escape'){e.preventDefault();closeCart();}
    if(e.key==='Tab'){
      const controls=Array.from(drawer.querySelectorAll('button:not(:disabled), a[href]')).filter(node=>node.getClientRects().length);
      const first=controls[0],last=controls[controls.length-1];
      if(e.shiftKey && (document.activeElement===first || !drawer.contains(document.activeElement))){e.preventDefault();last.focus();}
      else if(!e.shiftKey && (document.activeElement===last || !drawer.contains(document.activeElement))){e.preventDefault();first.focus();}
    }
  });
  byId('drawer-items').addEventListener('click',e=>{
    const btn=e.target.closest('button');if(!btn)return;
    if(btn.classList.contains('cart-empty-shop-link')){
      closeCart();
      const shop=byId('shop');if(shop)shop.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});else location.assign('/#shop');
      return;
    }
    if(btn.dataset.qty)changeQty(btn.dataset.qty,Number(btn.dataset.step));
    if(btn.dataset.remove){const p=productById(btn.dataset.remove);delete cart[btn.dataset.remove];if(!save())return;renderDrawer();announceCart(`${p?.name||'Unavailable item'} removed from your bag.`);}
  });
  byId('checkout-button').addEventListener('click', () => {
    if(!contextReady||loading||storageError||byId('checkout-button').disabled)return;
    if(window.ODJ_PUBLIC_PREVIEW === true || window.ODJ_CHECKOUT_OPEN === false){toast('Online orders will open soon.');return;}
    if(Object.keys(cart).some(id=>!productById(id))||validLines().some(({product,qty})=>qty>product.stock||qty>30)){toast('Update the highlighted items before continuing.');return;}
    if(!window.ODJ_GUEST_CHECKOUT_ENABLED && (!window.ODJ_CUSTOMER || !window.ODJ_CUSTOMER.signedIn)){
      window.location.assign('/account?next=checkout');return;
    }
    if(!validLines().length){toast('Add a product to your bag first.');return;}
    window.location.assign('/checkout');
  });

  window.TrueMeritBag={open:openCart,add,toast,refresh};
  window.addEventListener('storage',event=>{if(event.key===key||event.key===null)refresh();});
  window.addEventListener('pageshow',refresh);
  document.addEventListener('truemerit:bag-changed',event=>{if(event.detail?.source!=='shared-bag')refresh();});
  readCart();updateCounters();
  if(new URLSearchParams(location.search).has('cart')&&location.pathname==='/')openCart();
})();
