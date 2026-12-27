"""Answer one question with every configured model side by side, through the normal budgeted path."""
import asyncio
from app.config import get_settings
from app.core.exceptions import BudgetExceededError, ProviderError
from app.routing.router import PinnedModelRouter
from app.schemas.request import QueryRequest
from app.services.query_service import QueryService


async def compare_models(query_service: QueryService, query: str, tenant: str) -> dict:
    cfg=get_settings()
    models=list(dict.fromkeys([cfg.small_model,cfg.large_model]))

    async def run(model: str) -> dict:
        service=QueryService(cache=query_service.cache,provider=query_service.provider,
                             router=PinnedModelRouter(model),budget_ledger=query_service.budgets)
        request=QueryRequest(query=query,use_cache=False,query_preview=f'[compare] {query}'[:500])
        try:
            r=await service.run(request,tenant)
        except BudgetExceededError as exc:
            return {'model':model,'status':'budget_exceeded','error':str(exc)}
        except ProviderError as exc:
            return {'model':model,'status':'error','error':str(exc)}
        except ValueError as exc:
            return {'model':model,'status':'error','error':str(exc)}
        except Exception:
            return {'model':model,'status':'error','error':'Generation failed; the request was recorded.'}
        return {'model':model,'status':'success','answer':r['answer'],'returned_model':r['model'],
                'provider':r['provider'],'request_id':r['request_id'],'input_tokens':r['input_tokens'],
                'output_tokens':r['output_tokens'],'estimated_cost_usd':r['estimated_cost_usd'],
                'actual_cost_usd':r['actual_cost_usd'],'usage_source':r['usage_source'],'latency_ms':r['latency_ms']}

    results=await asyncio.gather(*(run(m) for m in models))
    ok=[r for r in results if r['status']=='success']
    summary=None
    if ok:
        cheapest=min(ok,key=lambda r:r['estimated_cost_usd']); fastest=min(ok,key=lambda r:r['latency_ms'])
        priciest=max(ok,key=lambda r:r['estimated_cost_usd'])
        saving=priciest['estimated_cost_usd']-cheapest['estimated_cost_usd']
        summary={'cheapest_model':cheapest['model'],'fastest_model':fastest['model'],
                 'cost_difference_usd':round(saving,10),
                 'savings_percent':round(100*saving/priciest['estimated_cost_usd'],1) if priciest['estimated_cost_usd']>0 else 0.0,
                 'cost_ratio':round(priciest['estimated_cost_usd']/cheapest['estimated_cost_usd'],2) if cheapest['estimated_cost_usd']>0 else None}
    return {'query':query,'results':results,'summary':summary}
