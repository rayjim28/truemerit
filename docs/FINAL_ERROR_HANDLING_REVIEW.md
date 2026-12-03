# Final error-handling review

This checklist is a release gate, not a claim that the scenarios below have passed.
Validate against an isolated development or staging store, without real charges,
production data changes, or customer email sends.

## Customer-facing pages

- [ ] Home, navigation, search and catalog: empty search, unavailable or archived product, broken images, failed catalog requests, mobile menu and keyboard recovery.
- [ ] Product details and bag: invalid product or bundle, stock changes, invalid quantities, stale cart, failed requests and duplicate clicks.
- [ ] Checkout: unavailable checkout, invalid input, inventory conflicts, quote failures, Stripe handoff errors, cancellation, delayed payment confirmation and safe recovery without duplicate charges.
- [ ] Customer accounts: invalid credentials, expired sessions, validation, rate limits, unavailable email delivery, expired or invalid verification/reset links and failed account changes.
- [ ] Orders: missing or unauthorized orders, guest lookup failures, expired guest links, unknown payment states and unavailable tracking details.
- [ ] Newsletter and wholesale: invalid submissions, duplicates, request timeouts, rejected responses and clear confirmation of queued versus delivered messages.
- [ ] Shipping, returns and contact: missing owner policy or contact details; actionable fallback without inventing business terms.
- [ ] Unknown pages, forbidden access, unavailable service and unexpected server errors: branded HTML recovery pages where appropriate, accurate HTTP status, no sensitive data or traceback.

## Administrator pages

- [ ] Admin sign-in and session expiry: invalid credentials, throttling, expired or unauthorized sessions; safe sign-in recovery.
- [ ] Overview and analytics: failed requests, empty data and honest stale-data indicators.
- [ ] Inventory and product editor: failed saves/uploads, invalid fields, duplicate actions, stock conflicts, archived/deleted records and preservation of unsaved changes.
- [ ] Bundles: invalid components, stale stock, failed edits and publish/archive failures.
- [ ] Orders and refunds: rejected state changes, failed refund reconciliation, duplicate requests and no misleading success messages.
- [ ] Wholesale and marketing: failed loading or queuing, delivery failures, duplicate sends and draft preservation.
- [ ] Store settings: invalid values, save/reload failures, unsaved changes and unavailable notification queue.
- [ ] Launch checklist: unavailable readiness data, blocked checkout, failed approval/pause and stale server state; fail closed.

## Shared acceptance criteria

- [ ] Verify actual responses and UI on desktop and mobile; check keyboard focus, accessible feedback, contrast and overflow.
- [ ] Distinguish loading, empty, success, failed and stale states; re-enable controls after safe failures.
- [ ] Preserve API response contracts, HTTP statuses, authentication, authorization, rate limits and checkout safeguards.
- [ ] Never expose credentials, signed tokens, personal data or internal exception details in public error messages.
- [ ] Do not automatically retry non-idempotent payment, refund or mutation requests.
- [ ] Run the full automated suite, including failure-path tests, before declaring the review complete.

Record actual passing tests and any unresolved issues in the review pull request.

## Security review implementation notes

Implemented on the review branch: redacted validation responses, stricter browser-origin checks, atomic registration plus verification queueing, wholesale availability and duplicate-reply protection, consistent admin upload errors, stale analytics clearing, and checkout submission lock after an uncertain payment request. Automated regressions added; execution and actual browser failure simulations remain outstanding. The checkout lock is page-local, not a server-side end-to-end idempotency guarantee. Production payment, email delivery, dependency/security scanning and concurrent-request verification remain release checks.
