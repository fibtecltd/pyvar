# Going live with Stripe

**Status (2026-12-29): a plan. Stripe is still in its sandbox, and prod's checkout is restricted
(`stripe_checkout_restricted`).** This is the short order of work; the detail is in `docs/plan-pro-tier-stripe.md`, sections 5,
10 and 11. Read from the code on 2026-12-29; nothing was run in Stripe or AWS.

## Before switching

1. **Account.** Activated for live payments; business name, address and support contact; statement descriptor; receipts and
   branding.
2. **Sandbox data in prod.** An account that started a test checkout, finished or not, keeps its sandbox customer ID, and
   `api/routes/billing.py` reuses it, so its live checkout would fail. For each such account, clear the stored customer ID and
   any Pro tier that came from a test payment (no script does this yet).
3. **Key.** A restricted key with only what the code calls (Customers, Checkout Sessions, customer portal); confirm the
   permission names in the sandbox first. Live keys go straight into AWS Secrets Manager: never into a chat, a file or a log.

## Switching prod

4. Live product and price (£50 a month, tax inclusive).
5. Live Stripe Tax set-up: registrations and invoice settings are per mode.
6. Failed-payment settings (retries, cancel the subscription when they all fail, customer e-mails) and the billing portal.
7. Live webhook endpoint `{API base}/api/v1/billing/webhook`, with exactly `checkout.session.completed` and
   `customer.subscription.deleted`.
8. Overwrite `pyvar/prod/stripe-secret-key`, `pyvar/prod/stripe-webhook-secret` and `pyvar/prod/stripe-price-id-pro`, then
   **restart the API tasks**: the values are kept for a task's life.
9. Delete or disable the sandbox endpoint that points at prod.

## Proving it

10. With the checkout gate still on, the owner buys Pro with their own account and card, checks the invoice and the tier, then
    cancels and refunds. Card fees are not returned on a refund.
11. Remove the `stripe_checkout_restricted=True` line of the prod override, and its expected value in
    `tests/test_cdk_stripe_checkout_gate.py` (one pull request; it starts a pipeline run).

## Backing out

Turn the checkout gate back on to stop new sales. Do not restore sandbox keys once a real customer has paid: their later events
could not be verified.
