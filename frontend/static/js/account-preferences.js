(() => {
  'use strict';
  const root = document.getElementById('account-email-updates');
  if (!root) return;
  const byId = id => document.getElementById(id);
  const status = byId('marketing-status');
  const description = byId('marketing-description');
  const feedback = byId('marketing-feedback');
  const optOut = byId('marketing-opt-out');
  const join = byId('marketing-join');
  const refresh = byId('marketing-refresh');
  const signin = byId('marketing-signin');
  const states = {
    confirmed: ['Subscribed', 'You’re signed up for occasional product news and offers. You can unsubscribe at any time.'],
    pending: ['Confirmation needed', 'Use the confirmation link in your email to finish signing up. Marketing emails stay off until you confirm.'],
    unsubscribed: ['Unsubscribed', 'Marketing emails are off. You can sign up again whenever you like.'],
    not_subscribed: ['Not subscribed', 'You haven’t signed up for marketing emails. Join through the storefront consent form if you’d like to receive updates.'],
  };
  let busy = false, sessionEnded = false, savedStatus = null;
  function message(text, state = 'error') {
    feedback.textContent = text;
    feedback.dataset.state = state;
  }
  function render(value) {
    savedStatus = value;
    status.textContent = states[value][0];
    description.textContent = states[value][1];
    status.dataset.state = value;
    optOut.hidden = !['confirmed', 'pending'].includes(value);
    optOut.textContent = value === 'pending' ? 'Cancel signup' : 'Unsubscribe';
    join.hidden = !['unsubscribed', 'not_subscribed'].includes(value);
    join.textContent = value === 'unsubscribed' ? 'Sign up again' : 'Join email updates';
    refresh.textContent = 'Refresh status';
    signin.hidden = true;
  }
  function setBusy(value) {
    busy = value;
    root.setAttribute('aria-busy', String(value));
    optOut.disabled = value || sessionEnded;
    refresh.disabled = value || sessionEnded;
  }
  function endSession() {
    sessionEnded = true;
    savedStatus = null;
    status.textContent = 'Sign in needed';
    status.dataset.state = 'unavailable';
    description.textContent = 'Sign in again to view and manage your email preferences.';
    optOut.hidden = join.hidden = refresh.hidden = true;
    signin.hidden = false;
    message('');
  }
  async function load(focus = false) {
    if (busy || sessionEnded) return;
    setBusy(true);
    refresh.textContent = 'Checking…';
    message(savedStatus ? 'Checking your latest email preference…' : '', 'loading');
    try {
      const response = await fetch('/api/account/marketing', {credentials:'same-origin', cache:'no-store'});
      if (response.status === 401) { endSession(); return; }
      if (!response.ok) throw Error('Status unavailable');
      const data = await response.json();
      if (!Object.hasOwn(states, data?.status)) throw Error('Unknown status');
      render(data.status);
      message('');
    } catch {
      if (!savedStatus) {
        status.textContent = 'Status unavailable';
        status.dataset.state = 'unavailable';
        description.textContent = 'We couldn’t load your email preference. Try again to see your current status.';
      }
      message('We couldn’t refresh your status. Check your connection and try again.');
      refresh.textContent = 'Try again';
    } finally {
      setBusy(false);
      if (focus) status.focus();
    }
  }
  refresh.addEventListener('click', () => load(true));
  optOut.addEventListener('click', async () => {
    if (busy || sessionEnded || !['confirmed', 'pending'].includes(savedStatus)) return;
    const wasPending = savedStatus === 'pending';
    setBusy(true);
    optOut.textContent = wasPending ? 'Cancelling…' : 'Unsubscribing…';
    message('Saving your preference…', 'loading');
    let changed = false;
    try {
      const response = await fetch('/api/account/marketing/unsubscribe', {method:'POST', credentials:'same-origin'});
      if (response.status === 401) { endSession(); return; }
      if (response.status === 403) { message('Please refresh this page and try again.'); return; }
      if (response.status === 429) { message('Too many requests. Please try again later.'); return; }
      if (!response.ok) throw Error('Unconfirmed change');
      const data = await response.json();
      if (data?.status !== 'unsubscribed') throw Error('Unconfirmed change');
      render('unsubscribed');
      message(wasPending ? 'Signup cancelled. Marketing emails are off.' : 'You’re unsubscribed. Marketing emails are off.', 'success');
      changed = true;
    } catch {
      message('We couldn’t confirm the change. Refresh your status before trying again.');
    } finally {
      if (!changed) optOut.textContent = wasPending ? 'Cancel signup' : 'Unsubscribe';
      setBusy(false);
      if (changed || sessionEnded) status.focus();
    }
  });
  load();
})();
