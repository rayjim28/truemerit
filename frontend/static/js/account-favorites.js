(() => {
  'use strict';
  const root = document.getElementById('account-favorites');
  if (!root) return;
  const byId = id => document.getElementById(id);
  const list = byId('favorite-items');
  const count = byId('favorites-count');
  const feedback = byId('favorites-feedback');
  const refresh = byId('favorites-refresh');
  const state = byId('favorites-state');
  const stateTitle = byId('favorites-state-title');
  const stateCopy = byId('favorites-state-copy');
  const shop = byId('favorites-shop');
  const signin = byId('favorites-signin');
  let items = [], loaded = false, busy = false, sessionEnded = false;
  const money = value => new Intl.NumberFormat('en-US', {style:'currency', currency:'USD'}).format(value / 100);
  const esc = value => String(value).replace(/[&<>"']/g, char => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));
  function imageUrl(value) {
    if (typeof value === 'string') {
      if (/^\/(?!\/)/.test(value) && !/[\\\r\n]/.test(value)) return value;
      try { const url = new URL(value); if (['http:', 'https:'].includes(url.protocol)) return url.href; } catch {}
    }
    return '/static/images/default.svg';
  }
  function validItems(value) {
    if (!Array.isArray(value)) return false;
    const ids = new Set();
    return value.every(item => {
      if (!item || !Number.isSafeInteger(item.id) || item.id === 0 || ids.has(item.id) ||
          typeof item.name !== 'string' || !item.name.trim() ||
          !Number.isSafeInteger(item.price_cents) || item.price_cents < 0 ||
          !Number.isSafeInteger(item.stock) || item.stock < 0) return false;
      ids.add(item.id); return true;
    });
  }
  function message(text, tone = 'error') { feedback.textContent = text; feedback.dataset.state = tone; }
  function setBusy(value) {
    busy = value; root.setAttribute('aria-busy', String(value));
    refresh.disabled = value || sessionEnded;
    list.querySelectorAll('[data-unsave]').forEach(button => { button.disabled = value || sessionEnded; });
  }
  function render() {
    count.textContent = items.length + (items.length === 1 ? ' saved product' : ' saved products');
    count.hidden = false; state.hidden = items.length > 0; list.hidden = items.length === 0;
    state.dataset.state = 'empty'; stateTitle.textContent = 'No saved products yet.';
    stateCopy.textContent = 'Tap the heart on a product while you shop, then find your favorites here.';
    shop.hidden = false; signin.hidden = true;
    list.innerHTML = items.map(item => {
      const href = '/products/' + encodeURIComponent(item.id);
      return `<article class="tm-favorite-card" aria-labelledby="favorite-title-${item.id}"><img class="tm-favorite-image" src="${esc(imageUrl(item.image_url))}" alt="" loading="lazy" width="104" height="104"><div class="tm-favorite-details"><h3 id="favorite-title-${item.id}" class="tm-favorite-title"><a href="${href}">${esc(item.name)}</a></h3><p class="tm-favorite-price">${money(item.price_cents)}</p><span class="tm-favorite-stock${item.stock === 0 ? ' is-sold-out' : ''}">${item.stock === 0 ? 'Out of stock' : 'In stock'}</span></div><div class="tm-favorite-actions"><a class="tm-favorites-primary" href="${href}">View product</a><button class="tm-favorite-remove" type="button" data-unsave="${item.id}" aria-label="${esc('Remove ' + item.name + ' from saved products')}">Remove</button></div></article>`;
    }).join('');
    list.querySelectorAll('img').forEach(image => image.addEventListener('error', () => { image.src = '/static/images/default.svg'; }, {once:true}));
  }
  function endSession() {
    sessionEnded = true; items = []; list.innerHTML = ''; list.hidden = true; count.hidden = true;
    state.hidden = false; state.dataset.state = 'session';
    stateTitle.textContent = 'Sign in to see your saved products.';
    stateCopy.textContent = 'Your session has ended. Sign in again to view and manage your favorites.';
    shop.hidden = true; signin.hidden = false; refresh.hidden = true; message('');
  }
  async function load(focus = false) {
    if (busy || sessionEnded) return;
    setBusy(true); refresh.textContent = 'Refreshing…';
    message(loaded ? 'Refreshing your saved products…' : '', 'loading');
    try {
      const response = await fetch('/api/account/favorites', {credentials:'same-origin', cache:'no-store'});
      if (response.status === 401) { endSession(); return; }
      if (!response.ok) throw Error('List unavailable');
      const data = await response.json();
      if (!validItems(data?.items)) throw Error('Invalid product list');
      items = data.items; loaded = true; render(); message(''); refresh.textContent = 'Refresh list';
    } catch {
      if (!loaded) {
        state.hidden = false; state.dataset.state = 'error';
        stateTitle.textContent = 'Your saved products couldn’t load.';
        stateCopy.textContent = 'Try again to see the products saved to your account.';
        shop.hidden = true;
      }
      message('We couldn’t refresh your saved products. Check your connection and try again.');
      refresh.textContent = 'Try again';
    } finally {
      setBusy(false);
      if (focus) (state.hidden ? byId('favorites-title') : stateTitle).focus();
    }
  }
  refresh.addEventListener('click', () => load(true));
  list.addEventListener('click', async event => {
    const button = event.target.closest('[data-unsave]');
    if (!button || !list.contains(button) || busy || sessionEnded) return;
    const index = items.findIndex(item => String(item.id) === button.dataset.unsave);
    if (index < 0) return;
    const item = items[index]; let removed = false;
    setBusy(true); button.textContent = 'Removing…'; message('Removing ' + item.name + '…', 'loading');
    try {
      const response = await fetch('/api/account/favorites/' + encodeURIComponent(item.id), {method:'DELETE', credentials:'same-origin'});
      if (response.status === 401) { endSession(); return; }
      if (response.status === 403) { message('Please refresh this page and try again.'); return; }
      if (response.status === 429) { message('Too many requests. Please try again later.'); return; }
      if (!response.ok) throw Error('Unconfirmed removal');
      const data = await response.json();
      if (data?.saved !== false) throw Error('Unconfirmed removal');
      items = items.filter(saved => saved.id !== item.id); render(); removed = true;
      message('Removed ' + item.name + ' from your saved products.', 'success');
    } catch {
      message('We couldn’t confirm removal. Refresh the list before trying again.');
    } finally {
      button.textContent = 'Remove'; setBusy(false);
      if (sessionEnded || (removed && !items.length)) stateTitle.focus();
      else if (removed) list.querySelectorAll('.tm-favorite-title a')[Math.min(index, items.length - 1)]?.focus();
    }
  });
  load();
})();
