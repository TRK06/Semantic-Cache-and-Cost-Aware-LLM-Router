# Routing and cost accounting

## Model selection

`ComplexityClassifier` uses task cues and query shape. `quality=high` requires a large-capability model; complex tasks prefer it. Economy/simple/moderate requests may use the lower-priced profile. Rules and scoring share the same eligibility filter: models exceeding either supplied `max_cost_usd` or the remaining month-to-date estimate are excluded before a model is selected. The score/rule preference can only choose among eligible models.

A `RoutingDecision` includes the model, reason, complexity, estimated input/output tokens, estimated cost, budget type and only a fallback model that also satisfies quality and both limits. If no eligible model fits, `BudgetExceededError` is recorded and the API returns HTTP 402; no over-budget model is silently selected. Cache hits are checked first because they have no estimated generation cost.

## Fallback

At most two provider attempts occur: the chosen model, then one alternate already verified as eligible under quality and budget constraints. Exceptions/timeouts or empty output trigger fallback. No recursive retry. If the chosen high-quality model fails and no other model satisfies that quality tier, the request fails rather than silently downgrading.

## Cost formula and limit semantics

`(estimated_input_tokens × input_USD_per_million + configured_max_output_tokens × output_USD_per_million) / 1,000,000` is the conservative pre-selection estimate. The router uses provider-specific `tiktoken` when installed or a transparent `ceil(characters/4)` approximation otherwise, and a configured output-token cap. Actual post-response telemetry uses provider token counts when available.

The hard filter is hard against **configured estimated cost**, not a guarantee of exact invoice spend: token approximation, provider price changes, model-specific request semantics, telemetry errors, and other callers can differ. Unknown requested model IDs fail accounting rather than silently receiving a zero price. Exact provider aliases can be configured with `MODEL_PRICE_ALIASES`; recognized date/version suffixes resolve only from configured profiles. An unknown provider-returned ID is priced at the highest configured input and output rates independently, with conservative pricing provenance, rather than zero; the returned ID is preserved. Update rates and `PRICING_VERSION`.

Responses and SQL rows keep `estimated_cost_usd` separate from nullable `actual_cost_usd`. Actual cost is populated only when the provider explicitly reports a USD-denominated cost field. Missing token usage is estimated and labeled `usage_source=estimated`; partial usage is labeled `mixed`; fully reported input and output usage is labeled `provider`. `pricing_version` is recorded with every request.

## Separate budget limits

`max_cost_usd` is a per-request limit. `MONTHLY_BUDGET_USD` is a separate tenant-scoped month-to-date estimated-spend limit. Before generation, the SQL ledger atomically reserves a conservative hold using the highest configured input and output rates independently, with estimated input and maximum output tokens. Its conditional account-row update prevents simultaneous requests from spending the same remaining amount. A successful request converts the hold to final estimated spend; a failed request releases it; a more expensive fallback must atomically top up first. Because the hold is deliberately conservative, it may reject after model selection even when the selected profile's point estimate would fit. A cache hit can still be served at zero generation cost when the month-to-date amount is exhausted.

The reservation is atomic for this service's estimated-cost ledger, but it is not an invoice guarantee. Provider timeouts can be ambiguous about whether work was billed; token estimates can differ; and external callers that bypass this ledger are not covered. A SQL budget read failure fails closed at zero remaining budget. Successful holds are idempotently reconciled. Use provider reconciliation and a trusted gateway for strict financial accounting.

## Concurrent cache misses

Within a process, identical eligible cache misses are coalesced by tenant, normalized query, metadata, KB version, quality, provider and generation configuration. Waiters recheck cache after the leader stores its response instead of starting another generation. Waiters time out with HTTP 503 after `REQUEST_COALESCE_TIMEOUT_SECONDS`. The lock is process-local; multiple API workers/hosts can still race unless an equivalent distributed lock is deployed.

## Strategy

The router defaults to explainable rules; callers may select `routing_strategy=scoring`. Scoring combines configured capability tier, estimated price and starter latency profiles. These latency profiles are not live measurements. Quality/latency prediction must be evaluated before treating the score as an optimizer.
