(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const signin = $('customer-signin');
  const register = $('customer-register');
  const feedback = $('account-feedback');
  const selected = new URLSearchParams(location.search);
  const afterAuth = selected.get('next') === 'checkout' ? '/checkout' : '/account';
  function changeTab(toRegister) {
    signin.hidden = toRegister;
    register.hidden = !toRegister;
    $('tab-signin').classList.toggle('active', !toRegister);
    $('tab-register').classList.toggle('active', toRegister);
    $('tab-signin').setAttribute('aria-selected', String(!toRegister));
    $('tab-register').setAttribute('aria-selected', String(toRegister));
    feedback.textContent = '';
  }
  if (signin && register) {
    $('tab-signin').addEventListener('click', () => changeTab(false));
    $('tab-register').addEventListener('click', () => changeTab(true));
    if (selected.get('mode') === 'register') changeTab(true);
    async function send(form, endpoint) {
      const button = form.querySelector('button[type="submit"]');
      const data = Object.fromEntries(new FormData(form).entries());
      if (form === register && data.password !== $('register-confirm').value) {
        feedback.textContent = 'Passwords do not match.'; return;
      }
      button.disabled = true;
      feedback.textContent = '';
      try {
        const response = await fetch(endpoint, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
        const result = await response.json();
        if (!response.ok) throw Error(typeof result.detail === 'string' ? result.detail : 'Check your information and try again.');
        location.assign(afterAuth);
      } catch (e) {
        feedback.textContent = e.message || 'Unable to sign in right now.';
        button.disabled = false;
      }
    }
    signin.addEventListener('submit', e => {e.preventDefault();send(signin, '/api/account/login');});
    register.addEventListener('submit', e => {e.preventDefault();send(register, '/api/account/register');});
  }
  if ($('forgot-open')) $('forgot-open').addEventListener('click',()=>{signin.hidden=true;register.hidden=true;$('forgot-form').hidden=false;feedback.textContent='Enter your account email to request a password reset link.';});
  if ($('forgot-back')) $('forgot-back').addEventListener('click',()=>{$('forgot-form').hidden=true;signin.hidden=false;feedback.textContent='';});
  if ($('forgot-form')) $('forgot-form').addEventListener('submit',async e=>{e.preventDefault();
    const btn=e.target.querySelector('[type=submit]');btn.disabled=true;
    try{const r=await fetch('/api/account/forgot-password',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:$('forgot-email').value})});
      const d=await r.json();if(!r.ok)throw Error(d.detail||'Unable to request reset.');feedback.textContent=d.message;
    }catch(err){feedback.textContent=err.message}finally{btn.disabled=false;}
  });
  if ($('change-password')) $('change-password').addEventListener('submit',async e=>{e.preventDefault();const btn=e.target.querySelector('button');const status=$('password-feedback');btn.disabled=true;
    try{const r=await fetch('/api/account/change-password',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(e.target)))});
      const d=await r.json();if(!r.ok)throw Error(d.detail||'Unable to update password.');status.textContent='Password updated. Please sign in again.';setTimeout(()=>location.assign('/account'),1200);
    }catch(err){status.textContent=err.message;btn.disabled=false;}
  });
  if ($('resend-verification')) $('resend-verification').addEventListener('click',async()=>{const b=$('resend-verification');b.disabled=true;
    try{const r=await fetch('/api/account/resend-verification',{method:'POST'});if(!r.ok)throw Error('Please try again later.');b.textContent='Verification requested';}
    catch(err){b.textContent=err.message;b.disabled=false;}
  });
  const marketingStatus=$('marketing-status');
  if(marketingStatus){
    const optOut=$('marketing-opt-out');
    fetch('/api/account/marketing').then(r=>r.json()).then(d=>{
      const statuses={confirmed:'Subscribed to TrueMerit updates.',pending:'Confirmation pending; marketing emails are not active.',unsubscribed:'Unsubscribed.',not_subscribed:'Not subscribed.'};
      marketingStatus.textContent=statuses[d.status]||'Not subscribed.';
      optOut.hidden=!['confirmed','pending'].includes(d.status);
    }).catch(()=>{marketingStatus.textContent='Could not load marketing preferences.';});
    optOut.addEventListener('click',async()=>{
      optOut.disabled=true;
      try{const r=await fetch('/api/account/marketing/unsubscribe',{method:'POST'});if(!r.ok)throw Error('Unable to update preferences.');optOut.hidden=true;marketingStatus.textContent='Unsubscribed.';}
      catch(err){marketingStatus.textContent=err.message;optOut.disabled=false;}
    });
  }
  const favorites=$('favorite-items');
  const money=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(n/100);
  const esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  async function loadFavorites(){
    if(!favorites)return;
    try{
      const r=await fetch('/api/account/favorites');if(!r.ok)throw Error('Unable to load favorites.');
      const d=await r.json();
      favorites.innerHTML=d.items.length?d.items.map(p=>`<article class="v73-fav-item"><img src="${esc(p.image_url||'/static/images/default.svg')}" alt=""><div><a href="/products/${p.id}">${esc(p.name)}</a><small>${money(p.price_cents)}</small></div><button type="button" data-unsave="${p.id}">Remove</button></article>`).join(''):'<p>No saved products yet. <a href="/#shop">Explore cleaning essentials <svg class="tm-arrow-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 19 19 5M9 5h10v10"/></svg></a></p>';
    }catch(err){favorites.textContent=err.message;}
  }
  if(favorites){
    loadFavorites();
    favorites.addEventListener('click',async e=>{
      const b=e.target.closest('[data-unsave]');if(!b)return;b.disabled=true;
      try{const r=await fetch('/api/account/favorites/'+b.dataset.unsave,{method:'DELETE'});if(!r.ok)throw Error('Could not remove favorite.');await loadFavorites();}
      catch(err){b.disabled=false;alert(err.message);}
    });
  }
  const reorderButtons = [...document.querySelectorAll('[data-buy-again]')];
  let reorderBusy = false;
  reorderButtons.forEach(button => {
    button.hidden = false;
    button.addEventListener('click', async () => {
      if (reorderBusy) return;
      reorderBusy = true;
      reorderButtons.forEach(other => { other.disabled = true; });
      const status = $(button.dataset.buyFeedback) || $('orders-feedback');
      const originalLabel = button.textContent;
      const show = (message, state = 'error') => {
        if (status) { status.textContent = message; status.dataset.state = state; }
      };
      let navigating = false;
      button.textContent = 'Adding to bag…';
      button.setAttribute('aria-busy', 'true');
      show('Checking current availability…', 'loading');
      try {
        let orderResponse, catalogResponse;
        try {
          [orderResponse, catalogResponse] = await Promise.all([
            fetch('/api/account/orders/' + encodeURIComponent(button.dataset.buyAgain), {credentials:'same-origin'}),
            fetch('/api/products', {credentials:'same-origin'}),
          ]);
        } catch {
          throw Error('We couldn’t review these products. Check your connection and try again.');
        }
        if (orderResponse.status === 401) throw Error('Please refresh this page and sign in again before adding these items.');
        if (!orderResponse.ok || !catalogResponse.ok) throw Error('We couldn’t review these products. Try again, or open the order for details.');
        let order, catalog;
        try {
          order = await orderResponse.json();
          catalog = await catalogResponse.json();
          if (!Array.isArray(order?.items) || !Array.isArray(catalog)) throw Error('Invalid response');
        } catch {
          throw Error('We couldn’t review these products. Try again, or open the order for details.');
        }
        const available = new Map(catalog.filter(product => product && Number.isSafeInteger(product.id) && product.id !== 0
          && product.active !== false && Number.isSafeInteger(product.price_cents) && product.price_cents > 0
          && Number.isSafeInteger(product.stock) && product.stock > 0).map(product => [product.id, product]));
        let cart;
        try {
          const raw = localStorage.getItem('odj-cart-v1');
          cart = raw === null ? {} : JSON.parse(raw);
          if (!cart || typeof cart !== 'object' || Array.isArray(cart)) throw Error('Invalid bag');
        } catch {
          throw Error('Your saved bag couldn’t be read. Open the shop and review your bag before adding these items.');
        }
        const nextCart = {...cart};
        let count = 0;
        for (const line of order.items) {
          const product = available.get(Number(line?.id));
          const quantity = Number(line?.qty);
          if (!product || !Number.isSafeInteger(quantity) || quantity < 1 || quantity > 30) continue;
          const current = Number(nextCart[product.id] ?? 0);
          if (!Number.isSafeInteger(current) || current < 0 || current > 30) {
            throw Error('Your saved bag needs a review. Open the shop and check its quantities before adding these items.');
          }
          const next = Math.min(product.stock, 30, current + quantity);
          if (next > current) { nextCart[product.id] = next; count += next - current; }
        }
        if (!count) throw Error('These items are unavailable or already at their stock limit in your bag. You can review the order or shop for other essentials.');
        try { localStorage.setItem('odj-cart-v1', JSON.stringify(nextCart)); }
        catch { throw Error('Your browser couldn’t save the bag. Try again, or add items from the shop.'); }
        show(count + (count === 1 ? ' item added to your bag.' : ' items added to your bag.'), 'success');
        location.assign('/?cart=1');
        navigating = true;
      } catch (error) {
        show(error.message || 'We couldn’t add these items. Please try again.');
      } finally {
        if (!navigating) {
          reorderBusy = false;
          reorderButtons.forEach(other => { other.disabled = false; });
          button.textContent = originalLabel;
          button.setAttribute('aria-busy', 'false');
        }
      }
    });
  });
  if ($('account-logout')) $('account-logout').addEventListener('click', async () => {
    const button = $('account-logout');
    if (button.disabled) return;
    button.disabled = true;
    const status = $('logout-feedback');
    if (status) status.textContent = 'Signing out…';
    try {
      const response = await fetch('/api/account/logout', {method:'POST', credentials:'same-origin'});
      if (!response.ok) throw Error('Sign out failed');
      location.assign('/account');
    } catch {
      if (status) status.textContent = 'We couldn’t sign you out. Please try again.';
      button.disabled = false;
    }
  });
})();
