(() => {
  'use strict';
  const root = document.getElementById('account-settings');
  if (!root) return;
  const byId = id => document.getElementById(id);
  const form = byId('change-password');
  const fields = byId('password-fields');
  const current = byId('security-current-password');
  const next = byId('security-new-password');
  const confirm = byId('security-confirm-password');
  const inputs = [current, next, confirm];
  const errors = ['current-password-error', 'new-password-error', 'confirm-password-error'];
  const submit = byId('password-submit');
  const visibility = byId('password-visibility');
  const feedback = byId('password-feedback');
  const recovery = byId('password-recovery-signin');
  const result = byId('password-result');
  const resultTitle = byId('password-result-title');
  const resultCopy = byId('password-result-copy');
  const verify = byId('resend-verification');
  const verifyFeedback = byId('verification-feedback');
  let busy = false, sessionEnded = false, verificationRequested = false, wrongCurrent = false;

  function message(target, text, state = 'error') {
    if (target) { target.textContent = text; target.dataset.state = state; }
  }
  function maskPasswords() {
    inputs.forEach(input => { input.type = 'password'; });
    visibility.textContent = 'Show passwords';
    visibility.setAttribute('aria-pressed', 'false');
  }
  function setBusy(value) {
    busy = value;
    fields.disabled = value || sessionEnded;
    submit.disabled = value || sessionEnded;
    visibility.disabled = value || sessionEnded;
    if (verify) verify.disabled = value || sessionEnded || verificationRequested;
  }
  function rules() {
    // Preserve every entered character and match the server's character count.
    current.setCustomValidity(wrongCurrent ? 'Your current password doesn’t match. Please try again.' : Array.from(current.value).length > 128 ? 'Use no more than 128 characters.' : '');
    const length = Array.from(next.value).length;
    next.setCustomValidity(next.value && (length < 12 || length > 128) ? 'Use between 12 and 128 characters for your new password.' : '');
    confirm.setCustomValidity(confirm.value && confirm.value !== next.value ? 'Your new passwords do not match.' : '');
  }
  function fieldMessage(input) {
    if (input.validity.valid) return '';
    if (!input.value) return input === current ? 'Enter your current password.' : input === next ? 'Enter a new password with 12–128 characters.' : 'Confirm your new password.';
    return input.validationMessage;
  }
  function showField(input, index) {
    input.setAttribute('aria-invalid', String(!input.validity.valid));
    byId(errors[index]).textContent = fieldMessage(input);
  }
  function endSession(success) {
    sessionEnded = true;
    inputs.forEach(input => { input.value = ''; input.setCustomValidity(''); });
    maskPasswords();
    form.hidden = true;
    message(feedback, '');
    recovery.hidden = true;
    if (verify) { verify.hidden = true; message(verifyFeedback, 'Sign in again to manage email verification.', 'info'); }
    result.dataset.state = success ? 'success' : 'session';
    resultTitle.textContent = success ? 'Password updated.' : 'Sign in to continue.';
    resultCopy.textContent = success ? 'You’ve been signed out on all devices. Sign in again with your new password.' : 'Your session has ended. Sign in again before making account changes.';
    result.hidden = false;
    resultTitle.focus();
  }
  visibility.hidden = false;
  setBusy(false);
  visibility.addEventListener('click', () => {
    if (busy || sessionEnded) return;
    const show = current.type === 'password';
    inputs.forEach(input => { input.type = show ? 'text' : 'password'; });
    visibility.textContent = show ? 'Hide passwords' : 'Show passwords';
    visibility.setAttribute('aria-pressed', String(show));
  });
  form.addEventListener('input', event => {
    if (!inputs.includes(event.target) || busy || sessionEnded) return;
    if (event.target === current) wrongCurrent = false;
    rules();
    inputs.forEach((input, index) => { if (input.hasAttribute('aria-invalid')) showField(input, index); });
    message(feedback, '');
    recovery.hidden = true;
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy || sessionEnded) return;
    rules();
    if (!form.checkValidity()) {
      inputs.forEach(showField);
      message(feedback, 'Check the highlighted password details.');
      inputs.find(input => !input.validity.valid)?.focus();
      return;
    }
    const payload = {current_password:current.value, new_password:next.value};
    setBusy(true);
    recovery.hidden = true;
    submit.textContent = 'Updating password…';
    submit.setAttribute('aria-busy', 'true');
    message(feedback, 'Updating your password…', 'loading');
    try {
      const response = await fetch('/api/account/change-password', {method:'POST', credentials:'same-origin', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
      if (response.status === 401) {
        const data = await response.json().catch(() => ({}));
        if (data.detail === 'Current password is incorrect.') {
          wrongCurrent = true;
          message(feedback, 'Check your current password and try again.');
        } else endSession(false);
        return;
      }
      if (response.status === 403) { message(feedback, 'Please refresh this page and try again.'); return; }
      if (response.status === 429) { message(feedback, 'Too many attempts. Please try again later.'); return; }
      if (response.status === 422) { message(feedback, 'Check your password details. Your new password must use 12–128 characters.'); return; }
      if (!response.ok) throw Error('Unconfirmed update');
      const data = await response.json();
      if (data?.ok !== true) throw Error('Unconfirmed update');
      endSession(true);
    } catch {
      message(feedback, 'We couldn’t confirm the update. Try signing in with your new password before trying again.');
      recovery.hidden = false;
    } finally {
      submit.textContent = 'Update password'; submit.setAttribute('aria-busy', 'false'); setBusy(false);
      // Disabled fields cannot receive focus or expose their validation message.
      if (wrongCurrent && !sessionEnded) { rules(); showField(current, 0); current.focus(); }
    }
  });
  verify?.addEventListener('click', async () => {
    if (busy || sessionEnded || verificationRequested) return;
    setBusy(true); verify.textContent = 'Requesting verification…'; verify.setAttribute('aria-busy', 'true');
    message(verifyFeedback, 'Requesting your verification email…', 'loading');
    try {
      const response = await fetch('/api/account/resend-verification', {method:'POST', credentials:'same-origin'});
      if (response.status === 401) { endSession(false); return; }
      if (response.status === 403) { message(verifyFeedback, 'Please refresh this page and try again.'); return; }
      if (response.status === 429) { message(verifyFeedback, 'Too many requests. Please try again later, or contact TrueMerit.'); return; }
      if (!response.ok) throw Error('Unconfirmed request');
      const data = await response.json(); if (data?.ok !== true) throw Error('Unconfirmed request');
      verificationRequested = true;
      message(verifyFeedback, 'Verification requested. Check your inbox and spam or junk folder. Refresh this status after you verify your email.', 'success');
    } catch {
      message(verifyFeedback, 'We couldn’t confirm the verification request. Please try again, or contact TrueMerit.');
    } finally {
      verify.textContent = verificationRequested ? 'Verification requested' : 'Resend verification email'; verify.setAttribute('aria-busy', 'false'); setBusy(false);
    }
  });
})();
