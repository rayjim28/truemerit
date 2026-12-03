(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const signin = $('customer-signin');
  const register = $('customer-register');
  const feedback = $('account-feedback');
  const selected = new URLSearchParams(location.search);
  const afterAuth = selected.get('next') === 'checkout' ? '/checkout' : '/account';
  const loginEmail = $('login-email');
  const loginPassword = $('login-password');
  const loginVisibility = $('login-visibility');
  const loginLabel = $('login-submit-label');
  const forgot = $('forgot-form');
  const registrationFields = ['register-name', 'register-email', 'register-password', 'register-confirm'].map($);
  const registerVisibility = $('register-visibility');
  const registerLabel = $('register-submit-label');
  const registerDefaultLabel = afterAuth === '/checkout' ? 'Create account and continue to checkout' : 'Create account';
  let authBusy = false;
  function showRegisterPasswords(visible) {
    registrationFields.slice(2).forEach(field => { field.type = visible ? 'text' : 'password'; });
    registerVisibility.textContent = visible ? 'Hide' : 'Show';
    registerVisibility.setAttribute('aria-label', visible ? 'Hide passwords' : 'Show passwords');
    registerVisibility.setAttribute('aria-pressed', String(visible));
  }
  function validateRegistration() {
    const [name, email, password, confirm] = registrationFields;
    const errors = [
      name.value.trim().length < 2 || name.value.length > 100 ? 'Enter your full name (2–100 characters).' : '',
      email.value.length > 255 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.value.trim()) ? 'Enter a valid email address.' : '',
      password.value.length < 12 || password.value.length > 128 ? 'Use 12–128 characters for your password.' : '',
      !confirm.value ? 'Confirm your password.' : confirm.value !== password.value ? 'Passwords do not match.' : ''
    ];
    registrationFields.forEach((field, index) => setLoginError(field, errors[index]));
    const first = errors.findIndex(Boolean);
    if (first !== -1) registrationFields[first].focus();
    return first === -1;
  }
  function showFeedback(message, state = '') {
    feedback.textContent = message;
    feedback.dataset.state = state;
  }
  function setLoginError(field, message) {
    field.setAttribute('aria-invalid', String(Boolean(message)));
    $(field.id + '-error').textContent = message;
  }
  function clearLoginErrors() {
    setLoginError(loginEmail, '');
    setLoginError(loginPassword, '');
  }
  function hidePassword() {
    loginPassword.type = 'password';
    loginVisibility.textContent = 'Show';
    loginVisibility.setAttribute('aria-label', 'Show password');
    loginVisibility.setAttribute('aria-pressed', 'false');
  }
  function changeTab(toRegister) {
    if (authBusy) return;
    signin.hidden = toRegister;
    register.hidden = !toRegister;
    if (forgot) forgot.hidden = true;
    $('tab-signin').classList.toggle('active', !toRegister);
    $('tab-register').classList.toggle('active', toRegister);
    $('tab-signin').setAttribute('aria-selected', String(!toRegister));
    $('tab-register').setAttribute('aria-selected', String(toRegister));
    clearLoginErrors();
    hidePassword();
    registrationFields.forEach(field => setLoginError(field, ''));
    showRegisterPasswords(false);
    showFeedback('');
  }
  if (signin && register) {
    const checkout = afterAuth === '/checkout';
    const checkoutNote = $('login-checkout-note');
    checkoutNote.hidden = !checkout;
    const defaultLabel = checkout ? 'Sign in and continue to checkout' : 'Sign in';
    loginLabel.textContent = defaultLabel;
    loginVisibility.hidden = false;
    $('register-checkout-note').hidden = !checkout;
    registerLabel.textContent = registerDefaultLabel;
    registerVisibility.hidden = false;
    registerVisibility.addEventListener('click', () => showRegisterPasswords(registrationFields[2].type === 'password'));
    registrationFields.forEach(field => field.addEventListener('input', () => {
      setLoginError(field, '');
      if (field === registrationFields[2]) setLoginError(registrationFields[3], '');
    }));
    loginVisibility.addEventListener('click', () => {
      const visible = loginPassword.type === 'password';
      loginPassword.type = visible ? 'text' : 'password';
      loginVisibility.textContent = visible ? 'Hide' : 'Show';
      loginVisibility.setAttribute('aria-label', visible ? 'Hide password' : 'Show password');
      loginVisibility.setAttribute('aria-pressed', String(visible));
    });
    loginEmail.addEventListener('input', () => setLoginError(loginEmail, ''));
    loginPassword.addEventListener('input', () => setLoginError(loginPassword, ''));
    $('tab-signin').addEventListener('click', () => changeTab(false));
    $('tab-register').addEventListener('click', () => changeTab(true));
    if (selected.get('mode') === 'register') changeTab(true);
    async function send(form, endpoint) {
      if (authBusy) return;
      const button = form.querySelector('button[type="submit"]');
      const signingIn = form === signin;
      const data = Object.fromEntries(new FormData(form).entries());
      showFeedback('');
      if (signingIn) {
        clearLoginErrors();
        const emailError = !loginEmail.value.trim() ? 'Enter your email address.' :
          loginEmail.validity.typeMismatch ? 'Enter a valid email address.' : '';
        const passwordError = !loginPassword.value ? 'Enter your password.' : '';
        setLoginError(loginEmail, emailError);
        setLoginError(loginPassword, passwordError);
        if (emailError || passwordError) {
          (emailError ? loginEmail : loginPassword).focus();
          return;
        }
      } else {
        if (!validateRegistration()) return;
        data.full_name = data.full_name.trim();
        data.email = data.email.trim();
      }
      authBusy = true;
      button.disabled = true;
      form.setAttribute('aria-busy', 'true');
      if (signingIn) loginLabel.textContent = 'Signing in…';
      else registerLabel.textContent = 'Creating account…';
      showFeedback(signingIn ? 'Signing in…' : 'Creating your account…', 'loading');
      let navigating = false;
      try {
        const response = await fetch(endpoint, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
        const result = await response.json();
        if (!response.ok) {
          const message = signingIn && [400, 401, 403].includes(response.status)
            ? 'Unable to sign in. Check your email and password and try again.'
            : signingIn && response.status === 429 ? 'Too many attempts. Please try again later.'
            : signingIn ? 'Unable to sign in right now. Please try again.'
            : response.status === 409 ? 'An account with that email already exists. Please sign in.'
            : response.status === 429 ? 'Too many attempts. Please try again later.'
            : response.status === 403 || response.status === 503 ? 'Account registration is currently unavailable. Please contact TrueMerit for help.'
            : 'Unable to create your account. Check your information and try again.';
          showFeedback(message, 'error');
          return;
        }
        location.assign(afterAuth);
        navigating = true;
      } catch {
        showFeedback('Unable to connect right now. Please try again.', 'error');
      } finally {
        if (!navigating) {
          authBusy = false;
          button.disabled = false;
          form.setAttribute('aria-busy', 'false');
          if (signingIn) loginLabel.textContent = defaultLabel;
          else registerLabel.textContent = registerDefaultLabel;
        }
      }
    }
    signin.addEventListener('submit', e => {e.preventDefault();return send(signin, '/api/account/login');});
    register.addEventListener('submit', e => {e.preventDefault();return send(register, '/api/account/register');});
  }
  if (forgot) {
    const email = $('forgot-email');
    const button = $('forgot-submit');
    const label = $('forgot-submit-label');
    const result = $('forgot-result');
    function resetRecovery() {
      result.hidden = true;
      button.hidden = false;
      email.readOnly = false;
      setLoginError(email, '');
      showFeedback('');
    }
    email.addEventListener('input', () => setLoginError(email, ''));
    $('forgot-open').addEventListener('click', () => {
      if (authBusy) return;
      signin.hidden = true; register.hidden = true; forgot.hidden = false;
      clearLoginErrors(); hidePassword(); resetRecovery();
      email.value = loginEmail.value;
      email.focus();
    });
    $('forgot-back').addEventListener('click', () => {
      if (authBusy) return;
      resetRecovery(); changeTab(false); loginEmail.focus();
    });
    $('forgot-retry').addEventListener('click', () => {
      if (authBusy) return;
      resetRecovery(); email.focus();
    });
    forgot.addEventListener('submit', async e => {
      e.preventDefault();
      if (authBusy || !result.hidden) return;
      showFeedback('');
      const address = email.value.trim();
      const error = !address ? 'Enter your account email address.' :
        address.length > 255 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address) ? 'Enter a valid email address.' : '';
      setLoginError(email, error);
      if (error) { email.focus(); return; }
      authBusy = true;
      button.disabled = true;
      email.readOnly = true;
      label.textContent = 'Requesting link…';
      forgot.setAttribute('aria-busy', 'true');
      showFeedback('Requesting password reset instructions…', 'loading');
      try {
        const response = await fetch('/api/account/forgot-password', {
          method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({email: address})
        });
        if (!response.ok) {
          showFeedback(response.status === 429 ? 'Too many requests. Please try again later.' : 'Unable to request a reset link right now. Please try again.', 'error');
          return;
        }
        const data = await response.json();
        if (!data.ok) throw Error('Unexpected response');
        showFeedback('');
        result.hidden = false;
        button.hidden = true;
        $('forgot-result-title').focus();
      } catch {
        showFeedback('Unable to complete your request. Please try again.', 'error');
      } finally {
        authBusy = false;
        button.disabled = false;
        email.readOnly = !result.hidden;
        label.textContent = 'Send reset link';
        forgot.setAttribute('aria-busy', 'false');
      }
    });
    if (selected.get('mode') === 'forgot') $('forgot-open').click();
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
        document.dispatchEvent(new Event('truemerit:bag-changed'));
        window.TrueMeritBag.open();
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
