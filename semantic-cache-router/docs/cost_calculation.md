# Cost calculation and budget enforcement

## Request estimates and actual provider cost

For a configured model, estimated cost is:

`estimated USD = (input_tokens × input_USD_per_million + output_tokens × output_USD_per_million) / 1,000,000`

Example: at $0.15 per million input tokens and $0.60 per million output tokens, 1,000 input and 500 output tokens estimate to `(1,000 × 0.15 + 500 × 0.60) / 1,000,000 = $0.00045`.

Model identifiers, prices, and `PRICING_VERSION` come from configuration. Update the price schedule and version together. Estimates record both version and the resolved pricing rule/alias, so later audit can identify the profile used. Exact provider-returned IDs map to configured IDs; `MODEL_PRICE_ALIASES` can explicitly map provider deployment IDs to `SMALL_MODEL` or `LARGE_MODEL` price profiles. Recognized date/version suffixes are handled only for known configured model identifiers. Unknown configured model IDs fail before a call rather than pricing at zero or borrowing an unrelated profile.

A provider-returned model identifier that is not recognized is not silently treated as free. QueryService explicitly requests the documented post-call fallback: the highest configured input rate and highest configured output rate are applied independently, and the pricing version records `conservative-max:<configured versions>`. The provider's returned ID and the fallback pricing rule remain visible. Direct cost-calculator calls and unknown pre-call/router model IDs still raise unless the caller explicitly requests this fallback.

After generation, provider-reported input/output token counts are used when available; missing dimensions are estimated independently with an approximate character-based fallback. `usage_source` distinguishes `provider`, `estimated`, `mixed`, `cache`, and `none`. This estimator is language/model dependent. `actual_cost_usd` is a separate nullable field populated only when the provider explicitly supplies an amount labeled in USD (for example `cost_usd` or `actual_cost_usd`). Generic ambiguous `cost` fields are ignored. The adapter does not fetch or reconcile invoices.

`estimated_savings_usd` compares usage to a configured large-model baseline. Cache-hit savings are approximated from query/answer token lengths. It is not a measured counterfactual; it excludes provider discounts, prompt caching, batch pricing, external retries, and quality differences. Never present it as verified savings.

## Atomic tenant/month reservation ledger

The SQL ledger keeps one account per tenant and UTC calendar month, separating committed estimated spend from outstanding reservations. Before a provider call, a conditional account update admits the reservation only when `spent + reserved + hold <= cap`. Concurrent requests contend on the same atomic SQL predicate rather than each reading and spending an identical stale remainder. SQLite and PostgreSQL are supported.

The initial hold is intentionally conservative: the router's estimated input plus configured maximum output tokens are priced at the highest configured input and output rates independently. This also protects against a provider returning an unexpected model ID. It can be larger than the eventual estimate, potentially rejecting a call earlier than a selected-model-only preflight would. A fallback with a higher hold must atomically top up the existing reservation before the second provider call. If the top-up is rejected, that provider call is not made.

After successful generation, reconciliation releases the hold and commits the final estimated usage. Ordinary failures release the hold with no estimated charge. A provider may still have billed a timed-out or partially completed request, so actual invoice spend can exceed the ledger. Reservation reconciliation and top-up use conditional reservation-state transitions and update the account in one transaction, preventing duplicate reconciliation and release/top-up races. Holds have a conservative lease (at least five minutes); stale rows are expired and released on subsequent ledger operations. Reconciliation failures are logged and counted; a later operation recovers stale holds.

This system protects estimated monthly spend for requests passing through the application. It does not guarantee invoice caps or include external provider calls. Use a larger operational margin for strict financial limits, monitor actual provider usage/invoices separately, and do not configure arbitrary public tenant IDs.

## Verification

`tests/unit/test_budget_reservations.py` covers SQLite concurrent reservations, reconciliation, expiry, and transition races. `tests/integration/test_budget_postgres_integration.py` covers the same atomic reservation behavior against a real PostgreSQL server when `POSTGRES_TEST_DATABASE_URL` points to a dedicated disposable database; each test creates and removes an isolated schema. Unknown/provider-model provenance and separate estimated/actual fields are covered by cost and QueryService regressions. These tests verify ledger accounting and API behavior, not provider invoices.
