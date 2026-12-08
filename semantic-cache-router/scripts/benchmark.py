#!/usr/bin/env python3
"""Reproducible matrix benchmark. Supports both offline simulation and live LLM calls."""
import asyncio, json, os, statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cache.semantic_cache import SemanticCache
from app.config import get_settings
from app.llm.cost_calculator import CostCalculator, estimate_tokens
from app.llm.provider import Provider
from app.routing.router import ModelRouter
from app.services.query_service import QueryService

def _get_benchmark_mode():
    """Determine benchmark mode from environment variables."""
    mode = os.getenv('BENCHMARK_MODE', 'offline').lower()
    if mode not in ('offline', 'live'):
        return 'offline'  # default
    return mode

def _get_benchmark_config():
    """Get benchmark configuration from environment variables."""
    mode = _get_benchmark_mode()

    # Configuration for live mode
    if mode == 'live':
        # Live benchmark parameters
        cfg = {
            'embedding_provider': os.getenv('BENCHMARK_EMBEDDING_PROVIDER', 'sentence-transformers'),
            'llm_provider': os.getenv('BENCHMARK_LLM_PROVIDER', 'openai'),
            'llm_api_key': os.getenv('BENCHMARK_LLM_API_KEY', ''),
            'llm_api_base': os.getenv('BENCHMARK_LLM_API_BASE', 'https://api.openai.com/v1'),
            'small_model': os.getenv('BENCHMARK_SMALL_MODEL', 'gpt-4o-mini'),
            'large_model': os.getenv('BENCHMARK_LARGE_MODEL', 'gpt-4o'),
            'use_real_provider': True
        }
        return mode, cfg

    # Offline configuration
    else:
        return 'offline', {
            'embedding_provider': 'hash',
            'llm_provider': 'mock',
            'use_real_provider': False
        }

# The offline harness intentionally opts into the non-semantic hash fallback.
mode, cfg = _get_benchmark_config()

# Configure embedding backend based on mode
if cfg['use_real_provider']:
    os.environ['EMBEDDING_PROVIDER'] = cfg['embedding_provider']
else:
    os.environ['EMBEDDING_PROVIDER'] = 'hash'

WORKLOAD = [
    {'id': 'q1', 'query': 'What is a semantic cache?', 'group': 'simple', 'repeat': False},
    {'id': 'q2', 'query': 'Define semantic caching.', 'group': 'paraphrase', 'repeat': False},
    {'id': 'q3', 'query': 'What is a semantic cache?', 'group': 'repeat', 'repeat': True},
    {'id': 'q4', 'query': 'Explain the trade-offs of semantic caching for a multi-tenant production architecture.', 'group': 'complex', 'repeat': False},
    {'id': 'q5', 'query': 'How can I reduce API latency?', 'group': 'simple', 'repeat': False},
    {'id': 'q6', 'query': 'How do I reduce response time from an API?', 'group': 'hard_negative', 'repeat': False},
    {'id': 'q7', 'query': 'Based on the previous message, what should I change in my code?', 'group': 'context_dependent', 'repeat': False},
    {'id': 'q8', 'query': 'Compare exact-match and semantic caching, then recommend invalidation rules.', 'group': 'complex', 'repeat': False},
    {'id': 'q9', 'query': 'How can I reduce API latency?', 'group': 'repeat', 'repeat': True},
]

async def run():
    cfg = get_settings()
    costs = CostCalculator()
    router = ModelRouter()
    output = {}

    # Build a live QueryService only when configured for live mode.
    live_mode = cfg['use_real_provider']
    live_provider = None
    if live_mode:
        live_provider = Provider()
        live_cache = SemanticCache()
        await live_cache.connect()
        live_query_service = QueryService(cache=live_cache, provider=live_provider)

    for label, mode in [('A_large_every', 'large'), ('B_small_every', 'small'),
                        ('C_semantic_cache_large_fallback', 'cache_large'),
                        ('D_semantic_cache_cost_router', 'cache_router'),
                        ('E_exact_cache_cost_router', 'exact_router')]:
        cache = SemanticCache()
        lat = []; total = 0.0; hits = 0; chosen = {}; cache_reused_correct = None
        for sample in WORKLOAD:
            start = time.perf_counter()
            q = sample['query']
            answer = None; model = None

            if mode in ('cache_large', 'cache_router', 'exact_router'):
                # benchmark E reproduces exact-key behavior by exact check only; others use configured semantic threshold.
                if mode == 'exact_router':
                    async with cache.lock:
                        match = next((v for v in cache.items.values() if v.tenant == 'benchmark' and v.version == 'v1' and v.query.casefold() == q.casefold()), None)
                    found = {'entry': match, 'similarity': 1.0, 'cache_type': 'exact'} if match else None
                else:
                    found = await cache.lookup(q, 'benchmark', 'v1')
                if found:
                    hits += 1
                    answer = found['entry'].response
                else:
                    model = cfg.large_model if mode == 'cache_large' else router.choose(q).selected_model
            else:
                model = cfg.large_model if mode == 'large' else cfg.small_model

            if not answer:
                if live_mode:
                    generated = await live_query_service.provider.generate(q, model)
                    answer = generated.answer
                    model = generated.model or model
                else:
                    answer = 'offline deterministic response: ' + q

                it = estimate_tokens(q)
                ot = estimate_tokens(answer)
                total += costs.estimate(model, it, ot)
                chosen[model] = chosen.get(model, 0) + 1

                if mode in ('cache_large', 'cache_router', 'exact_router'):
                    await cache.store(q, answer, model, 'benchmark', 'v1')

            lat.append((time.perf_counter() - start) * 1000)

        if live_mode:
            measurement_type = 'live_provider_benchmark'
            provider_calls = sum(chosen.values())
            note = 'Live provider calls were made for non-cache-hit queries. Latency includes network/provider latency.'
        else:
            measurement_type = 'simulated_offline_mock_replay'
            provider_calls = 0
            note = 'Mock/offline replay; precision, escalation and answer quality are unscored. Latency is this local deterministic harness, not network/provider latency.'

        output[label] = {'requests': len(WORKLOAD), 'llm_calls': sum(chosen.values()), 'cache_hits': hits,
            'cache_hit_rate': hits / len(WORKLOAD), 'estimated_cost_usd': round(total, 10),
            'cost_per_query_usd': round(total / len(WORKLOAD), 10),
            'p50_local_simulation_ms': round(statistics.median(lat), 4),
            'p95_local_simulation_ms': round(sorted(lat)[int(.95 * (len(lat) - 1))], 4),
            'model_distribution': chosen, 'cache_precision': None,
            'model_escalation_rate': None, 'answer_correctness': None, 'answer_relevance': None,
            'failure_rate': 0.0, 'note': note}
    if live_mode:
        await live_query_service.cache.close()

    report = {'title': 'Semantic Cache Router benchmark',
        'generated_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'measurement_type': measurement_type,
        'provider_calls': provider_calls,
        'dataset': WORKLOAD,
        'methodology': {'same_order_and_workload_for_each_configuration': True,
            'pricing_version': cfg.pricing_version,
            'token_estimate': 'ceil(characters/4), approximate',
            'cache_policy': 'configured threshold ' + str(cfg.semantic_threshold) + '; in-memory vector scan',
            'answer_quality': 'not measured; no real model or human evaluation was run',
            'cache_precision': 'not measured; no labeled relevance/correctness annotations',
            'model_escalation': 'not measured; mocked replay does not simulate provider failure/escalation',
            'latency': 'local Python harness wall clock only; not representative of service or API latency'},
        'results': output}
    target = Path(__file__).resolve().parents[1] / 'data' / 'benchmark_report.json'
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, indent=2))
    print(json.dumps({'report': str(target), 'summary': {k: {'cache_hits': v['cache_hits'], 'cost': v['estimated_cost_usd']} for k, v in output.items()}}, indent=2))
if __name__ == '__main__': asyncio.run(run())