(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const form = $('reset-form'), fields = $('reset-fields');
  const password = $('reset-pass'), confirm = $('reset-confirm');
  const button = $('reset-submit'), label = $('reset-submit-label'), visibility = $('reset-visibility');
  const feedback = $('reset-feedback');
  let token = new URLSearchParams(location.hash.replace(/^#/, '')).get('token') || '';
  history.replaceState(null, '', location.pathname);
  let busy = false;
  function show(message, state = '') {
    feedback.textContent = message;
    feedback.dataset.state = state;
  }
  function error(field, message) {
    field.setAttribute('aria-invalid', String(Boolean(message)));
    $(field.id + '-error').textContent = message;
  }
  function togglePasswords(visible) {
    password.type = confirm.type = visible ? 'text' : 'password';
    visibility.textContent = visible ? 'Hide' : 'Show';
    visibility.setAttribute('aria-label', visible ? 'Hide passwords' : 'Show passwords');
    visibility.setAttribute('aria-pressed', String(visible));
  }
  function finish(state, message = '') {
    token = '';
    password.value = confirm.value = '';
    togglePasswords(false);
    form.hidden = true;
    fields.disabled = true;
    show('');
    if (state === 'unavailable') $('reset-unavailable-copy').textContent = message;
    $('reset-' + state).hidden = false;
    $('reset-' + state + '-title').focus();
  }
  if (!token) {
    finish('unavailable', 'Open the complete link from your reset email, or request a fresh link to continue.');
    return;
  }
  fields.disabled = false;
  form.hidden = false;
  visibility.addEventListener('click', () => togglePasswords(password.type === 'password'));
  password.addEventListener('input', () => { error(password, ''); error(confirm, ''); });
  confirm.addEventListener('input', () => error(confirm, ''));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy || !token) return;
    const passError = password.value.length < 12 || password.value.length > 128 ? 'Use 12–128 characters for your new password.' : '';
    const confirmError = !confirm.value ? 'Confirm your new password.' : password.value !== confirm.value ? 'Passwords do not match.' : '';
    error(password, passError);
    error(confirm, confirmError);
    show('');
    if (passError || confirmError) { (passError ? password : confirm).focus(); return; }
    busy = true;
    fields.disabled = true;
    button.disabled = true;
    form.setAttribute('aria-busy', 'true');
    label.textContent = 'Saving password…';
    show('Updating your password…', 'loading');
    try {
      const response = await fetch('/api/account/reset-password', {
        method: 'POST', credentials: 'same-origin', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({token, new_password: password.value})
      });
      if ([400, 401, 404, 410].includes(response.status)) {
        finish('unavailable', 'This reset link is invalid, expired, or has already been used. Request a new link to continue.');
        return;
      }
      if (!response.ok) {
        show(response.status === 429 ? 'Too many attempts. Please try again later.' : 'Unable to update your password right now. Please try again.', 'error');
        return;
      }
      const result = await response.json();
      if (!result.ok) throw Error('Unexpected response');
      finish('success');
    } catch {
      show('We could not confirm your password update. Try again, or try signing in with your new password before requesting another link.', 'error');
    } finally {
      busy = false;
      form.setAttribute('aria-busy', 'false');
      if (token) {
        fields.disabled = false;
        button.disabled = false;
        label.textContent = 'Save new password';
      }
    }
  });
})();
