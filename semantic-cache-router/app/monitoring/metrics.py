from prometheus_client import Counter, Histogram, Gauge

REQUESTS=Counter('scr_requests_total','Requests processed',['status','cache'])
# Aggregate USD counters intentionally have no model, tenant, query, or provider-ID labels.
COST=Counter('scr_estimated_cost_usd_total','Internally estimated LLM cost in USD')
ACTUAL_COST=Counter('scr_provider_reported_actual_cost_usd_total','Provider-reported actual USD cost; not an invoice reconciliation')
LATENCY=Histogram('scr_request_latency_ms','End-to-end latency in milliseconds',buckets=(5,10,25,50,100,250,500,1000,2500,5000,10000))
CACHE_HITS=Counter('scr_cache_hits_total','Cache hits',['type'])
CACHE_LOOKUP_EVENTS=Counter('scr_cache_lookup_events_total','Cache lookup outcomes',['outcome'])
UNKNOWN_MODEL_PRICING=Counter('scr_unknown_model_pricing_events_total','Provider-returned model IDs priced with conservative configured rates')
BUDGET_RECONCILIATION_FAILURES=Counter('scr_budget_reconciliation_failures_total','Budget reconciliation database failures')
EXPIRED_BUDGET_RESERVATIONS=Counter('scr_expired_budget_reservations_total','Abandoned reservation leases expired')
UP=Gauge('scr_app_up','Application health')
