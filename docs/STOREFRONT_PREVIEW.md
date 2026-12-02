# Storefront review workflow

## Working branch

The reviewed homepage work was merged into `main` in PR #43 at
`1d856c41131ddba6603ec60826c9f9eb89ccd7cb`.

Product pages, the shopping bag, checkout, confirmation, guest lookup, and
order details were reviewed and merged in PR #44 at
`3b06870a5aadbbdae5b5fa5c0816557b8764fa8b`.

Account overview, order history, and security were reviewed and merged in
PR #45 at `432650db04a915dfd32be85ae43ff90e08b82f42`.

Use `feature/truemerit-account-polish` for the continuing account work. It now
continues from that reviewed merge. Review one section at a time at phone and desktop
widths, then merge the next set of changes after review.

## Local browser review

Use the Mac terminal and the local browser for section reviews. The existing
hosted preview is optional; it is not the primary review workflow.

```sh
cd ~/personal_projects/truemerit-release2-review
git fetch origin
git switch feature/truemerit-account-polish
git pull --ff-only
source .venv/bin/activate
APP_ENV=development PAYMENT_MODE=demo GUEST_CHECKOUT_ENABLED=true python -m uvicorn main:app --reload --port 8002
```

Open `http://localhost:8002`. Once the server is running, pull later branch
updates in a second terminal tab and refresh the browser.

## Existing hosted environments

| Purpose | Location |
| --- | --- |
| Production | https://www.truemeritsupply.com/ |
| Preview | https://truemerit-pr19-stage-26.onrender.com |
| Preview service | `truemerit-pr19-stage-26` in the existing ODJ workspace |

The optional preview service still deploys the completed
`feature/truemerit-storefront-polish` branch. Use local review for the new
account branch. Keep production on `main` and the new pull request in draft
while its sections are being reviewed.

The preview uses a disposable SQLite database at
`sqlite:////tmp/truemerit-preview.sqlite3`, its own media directory and generated
staging credentials. Checkout and marketing submissions are disabled. No live
payment credentials, customer records or orders belong in this environment.

Start the preview with:

```sh
python scripts/seed_storefront_preview.py && uvicorn main:app --host 0.0.0.0 --port $PORT
```

The seed command copies only published product listings from the store's public
catalog API, including public image URLs. It refuses every database except the
dedicated staging database. Preview records reset on a fresh deployment; they
do not modify production.

## Section reviews

For each section, check phone and desktop layout, readable text, alignment,
touch targets, links and any related menu or carousel behavior. Preserve
previously approved sections while applying the next change.

Include conditional sections such as Explore what goes next even when the
current catalog hides them. Use clearly labeled local test catalogs to review
one, two, and three suggestions without changing the owner's listings.

### Current review checklist

| Section | Status |
| --- | --- |
| Homepage sections and orange accents | Reviewed; merged in PR #43 |
| Product overview | Reviewed; merged in PR #44 |
| Related products | Reviewed; merged in PR #44 |
| Product footer | Reviewed; merged in PR #44 |
| Shopping bag | Reviewed; merged in PR #44 |
| Checkout | Reviewed; merged in PR #44 |
| Order confirmation | Reviewed; merged in PR #44 |
| Guest order lookup | Reviewed; merged in PR #44 |
| Order details and delivery tracking | Reviewed; merged in PR #44 |
| Account overview and order history | Reviewed; merged in PR #45 |
| Account security | Reviewed; merged in PR #45 |
| Email update preferences | Reviewed; on the account branch |
| Saved products | Ready for desktop and mobile review |
| Signed-out account access | Next after saved-product review; not started |

For the shopping bag, open **Cart** from the storefront. Check item names,
unit prices and line totals, quantity and Remove controls, the empty state,
and the summary while scrolling. Quantity controls stop at available stock;
cached unavailable or excess quantities show a correction message before the
customer can continue. Existing guest/account and ordering-availability rules
still determine the checkout action. Keyboard users can close with Escape,
stay inside the open dialog with Tab, and return to the cart trigger on close.

Local layout checks use isolated sample listings and the existing product
illustration without changing the owner's catalog or browser bag.

For checkout, add a product and continue from **Cart**, or open `/checkout`.
Both shipping prices come from the store's saved rates and display before a
service is selected. Check item quantities, the selected delivery service,
the subtotal and total before tax, and the main action. Desktop keeps the
summary alongside the items; phones include a **View summary** shortcut.
Payment details and the final tax calculation continue on Stripe.

The local command above enables guest demo checkout. Demo delivery fields use
readable labels, autocomplete, inline validation, and keyboard submission.
Payment, inventory, and total-calculation errors preserve the bag and offer
retry where applicable. Browser checks use simulated payment responses, so
they create no orders. Controller regressions also cover outdated quote
responses, repeated submit clicks, quantity limits, and payment destinations.
Review checkout before proceeding to order confirmation.

For order confirmation, place a local **demo order** from checkout and inspect
the saved confirmation. It shows the full test order ID, saved date, subtotal,
shipping, discount when applicable, and demo total. Its primary action opens the
same protected order details available to that customer or signed guest link.

The payment return page distinguishes confirmed, pending, incomplete, refunded,
and unknown payments. Only the stored payment state determines its message.
Pending customers can check the status again; a missing or unknown checkout
link does not claim that payment succeeded. The public return page does not
display customer information or private order contents. Order lookup and
support actions appear near the status, before the longer help text.

A confirmed payment removes only the quantities saved for the matching checkout
session. Pending payments, unrelated items, later additions, and repeated
receipt visits keep the appropriate bag contents. Browser checks use isolated
sample records and storage, with no real purchases or messages. Review this
section before continuing to guest order lookup and then order details.

For guest order lookup, open `/guest/order-lookup`. It uses the full 36-character
order ID and checkout email for a paid guest order. Pasted IDs with surrounding
spaces, an optional `#`, or uppercase letters are normalized before validation.
Invalid fields show inline guidance without sending a request. Success uses
the same conditional acknowledgement for matching and nonmatching details;
private order data is not displayed on the lookup page. The customer can use
different details after acknowledging the inbox message. Errors retain the
entered details, and repeated submissions are blocked while a request is busy.

Browser review uses simulated responses for lookup requests, so no email is
sent. Do not submit the live lookup form as part of a layout review. Continue
to order details and delivery tracking after this form has been reviewed.

For order details, open **View test order** from a local demo confirmation,
or **View order** from your account history. Guest links still require a signed,
unexpired token; account orders remain available only to their owner.

Check the full order ID, item quantities and line totals, shipping, saved tax,
discount, total, and any refund. Payment status and delivery progress appear
separately. Only the saved delivery stage is current; later stages remain
upcoming. Pending payments, demo orders, refunds, and unknown states do not
claim that a real delivery is in progress. Demo addresses and tracking are
explicitly labeled as samples.

**Refresh status** reloads the same protected order using GET. It does not
charge a card, send email, or contact a carrier. **Copy order ID** and **Copy
tracking number** provide confirmation or a manual-copy fallback if clipboard
access is unavailable. Long IDs, emails, product names and tracking numbers
wrap on phones. Browser review uses isolated sample orders only. Review this
section before continuing to the account overview and order history.

For the account overview, sign in at `/account` using a local test account.
Check the greeting, account details, email-verification label, and section
shortcuts. Order history appears before security, preferences, and saved
products. Cards use the same saved totals, payment labels, and delivery states
as order details. Demo totals clearly say they were not charged. Only the
signed-in customer's most recent 30 orders appear, with newest orders first.

**View order** opens that customer's protected order page. **Buy again** checks
current product and bundle availability and adds available quantities to the
existing bag, up to stock and quantity limits. It opens the bag for review;
it does not place an order. Concurrent clicks are blocked. Failed requests,
expired sessions, and storage problems show inline feedback and preserve the
bag. Sign out failures also offer retry. Browser review uses sample account
data, isolated storage, and simulated requests and navigation; it sends no
messages and changes no customer settings. Review account security next.

For account security, open `/account#account-settings` after signing in to your
local test account. Check the current, new, and confirm-password fields, the
12–128-character guidance, visibility toggle, matching validation, and clear
submission feedback. The password form sends JSON by POST and remains disabled
until its controller loads. Passwords are never trimmed, stored in browser
storage, or placed in a URL. Successful changes clear the fields and show an
explicit sign-in action; the existing server invalidates all older sessions.

Verification shows the saved account-email status. A request acknowledgement
does not mark the address verified or claim email delivery. A refresh action
loads the stored status after the customer uses their emailed link. Duplicate
requests are blocked, and request limits, expired sessions and failures have
clear feedback. Password changes and verification cannot submit concurrently.
Browser review uses synthetic passwords and simulated responses, so no real
credentials are changed and no verification email is sent. Continue with email
update preferences after this section has been reviewed.

For email preferences, open `/account#account-email-updates` after signing in.
Check subscribed, confirmation-needed, unsubscribed, and not-subscribed states.
Customers can unsubscribe or cancel a pending signup; signup and resubscription
continue through the storefront’s explicit consent form. A request failure or
unknown response never becomes “Not subscribed.” Refresh and retry are available;
an expired session offers sign-in. Successful changes require the server’s
unsubscribed response and focus the updated status. Duplicate requests are
blocked. Marketing preferences do not affect order or security emails.

Browser review uses sample accounts and simulated requests. No real subscription
is changed and no email is sent. Review saved products next.

For saved products, open `/account#account-favorites` after signing in. Check
product names, prices, in-stock/sold-out labels, View product links, and Remove
controls. Bundles keep their existing negative catalog IDs and detail links.
An empty list explains how to save products while shopping. Loading failures and
expired sessions have distinct states; they never claim the account is empty.
A failed refresh keeps the previous list visible. Removal needs the server’s
`saved: false` response before the card and count change. Failed or unconfirmed
removal offers inline feedback and refresh; requests cannot overlap. Keyboard
focus moves to the next product or the empty-state heading after removal.
Sample browser fixtures simulate all requests and never change real favorites,
subscriptions, credentials, or shopping bags. Review signed-out account access
next after the saved-products section has been approved.

### Featured picks

Best Seller and New Arrivals use published, in-stock products with a positive
price, the Featured setting enabled, and a matching `Best Seller` or `New`
badge. Empty groups are hidden. A single product does not need navigation
controls; multiple products support buttons, keyboard navigation and native
horizontal scrolling. Product links and details render without JavaScript.
