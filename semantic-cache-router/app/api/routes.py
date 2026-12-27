import asyncio, json
from collections import defaultdict
from pathlib import Path
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Request, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from app.llm.streaming import token_sink
from sqlalchemy import select, func
from app.schemas.request import QueryRequest, CacheSearchRequest
from app.services.query_service import QueryService
from app.core.security import tenant_id, rate_limit, require_api_key
from app.database.connection import session_factory
from app.database.models import RequestEvent, Conversation
from app.routing.router import ModelRouter
from app.cache.semantic_cache import SemanticCache
from app.config import get_settings
from app.monitoring.metrics import (REQUESTS,LATENCY,CACHE_HITS,
    BUDGET_RECONCILIATION_FAILURES)
from app.core.exceptions import BudgetExceededError, CoalescingTimeoutError, ProviderError
from app.cache.semantic_cache import default_generation_config
from app.services.budget_ledger import BudgetLedger
from app.services.budget_policy import BudgetPolicy
from app.services.conversation_service import ConversationService, ConversationNotFound
from app.services.request_reader import list_requests, get_request, request_filter_options, request_payload
from app.services.provider_health import ProviderHealth
from app.services.compare_service import compare_models
from app.schemas.request import CompareRequest
from app.schemas.conversation import ConversationCreate, ConversationRename, ChatMessageRequest, BudgetConfigUpdate

router=APIRouter(prefix='/api/v1',dependencies=[Depends(require_api_key)])
def get_service(request:Request)->QueryService: return request.app.state.query_service
def get_cache(request:Request)->SemanticCache: return request.app.state.query_service.cache
def get_conversations(request:Request)->ConversationService:
    service=getattr(request.app.state,'conversation_service',None)
    if service is None:
        service=ConversationService(query_service=request.app.state.query_service)
        request.app.state.conversation_service=service
    return service

def _conversation_error(exc: Exception):
    if isinstance(exc,BudgetExceededError):
        return HTTPException(status_code=402,detail={'code':'budget_exceeded','budget_type':exc.budget_type,
            'message':str(exc),'limit_usd':exc.limit_usd,'minimum_estimated_cost_usd':exc.minimum_estimated_cost_usd})
    if isinstance(exc,CoalescingTimeoutError):
        return HTTPException(status_code=503,detail={'code':'coalescing_timeout','message':str(exc)})
    if isinstance(exc,ProviderError):
        return HTTPException(status_code=503,detail={'code':exc.code,'message':str(exc)})
    if isinstance(exc,ValueError):
        return HTTPException(status_code=422,detail=str(exc))
    return HTTPException(status_code=502,detail='Upstream generation failed; request was recorded safely')

@router.post('/query',dependencies=[Depends(rate_limit)])
async def query(body:QueryRequest, service:QueryService=Depends(get_service), tenant:str=Depends(tenant_id)):
    try: result=await service.run(body,tenant)
    except BudgetExceededError as e:
        REQUESTS.labels(status='budget_exceeded',cache='none').inc()
        raise HTTPException(status_code=402,detail={'code':'budget_exceeded','budget_type':e.budget_type,'message':str(e),
            'limit_usd':e.limit_usd,'minimum_estimated_cost_usd':e.minimum_estimated_cost_usd})
    except CoalescingTimeoutError as e:
        REQUESTS.labels(status='coalescing_timeout',cache='miss').inc()
        raise HTTPException(status_code=503,detail={'code':'coalescing_timeout','message':str(e)})
    except ProviderError as e:
        REQUESTS.labels(status='provider_error',cache='miss').inc()
        raise HTTPException(status_code=503,detail={'code':e.code,'message':str(e)})
    except ValueError as e:
        REQUESTS.labels(status='invalid',cache='none').inc()
        raise HTTPException(status_code=422,detail=str(e))
    except Exception:
        REQUESTS.labels(status='error',cache='none').inc()
        raise HTTPException(status_code=502,detail='Upstream generation failed; request was recorded safely')
    REQUESTS.labels(status='success',cache='hit' if result['cache_hit'] else 'miss').inc(); LATENCY.observe(result['latency_ms'])
    if result['cache_hit']: CACHE_HITS.labels(type=result['cache_type'] or 'unknown').inc()
    return result

@router.post('/cache/search')
async def cache_search(body:CacheSearchRequest, cache:SemanticCache=Depends(get_cache), tenant:str=Depends(tenant_id)):
    cfg=get_settings()
    if cfg.semantic_cache_experimental_enabled and not cache.embeddings.available:
        raise HTTPException(status_code=503,detail='Configured embedding backend is unavailable; semantic cache search is disabled')
    matches=await cache.search(body.query,tenant,body.knowledge_base_version,body.metadata,quality=body.quality,
        provider=get_settings().llm_provider,generation_config=default_generation_config())
    return {'matches':matches,'threshold':cfg.semantic_threshold,'mode':cache.policy_status()['mode']}

@router.get('/cache/stats')
async def cache_stats(cache:SemanticCache=Depends(get_cache), tenant:str=Depends(tenant_id)): return await cache.stats(tenant)

@router.get('/cache/entries')
async def cache_entries(cache:SemanticCache=Depends(get_cache), tenant:str=Depends(tenant_id),
                        search:str|None=Query(default=None,max_length=500),
                        limit:int=Query(default=50,ge=1,le=200), offset:int=Query(default=0,ge=0)):
    return await cache.list_entries(tenant,search=search,limit=limit,offset=offset)

@router.get('/cache/policy')
async def cache_policy(cache:SemanticCache=Depends(get_cache)):
    cfg=get_settings()
    return {**cache.policy_status(),'cache_enabled':cfg.cache_enabled,'ttl_seconds':cfg.cache_ttl_seconds,
            'redis_enabled':cfg.redis_enabled,'redis_state':cache.redis_state,
            'exact_cache_available':cfg.cache_enabled,
            'semantic_cache_available':bool(cache.policy_status().get('effective_semantic_enabled'))}

# ---------------------------- Conversations ----------------------------
@router.get('/conversations')
async def conversations(service:ConversationService=Depends(get_conversations), tenant:str=Depends(tenant_id),
                        search:str|None=Query(default=None,max_length=200),
                        limit:int=Query(default=50,ge=1,le=100), offset:int=Query(default=0,ge=0)):
    return await service.list(tenant,search=search,limit=limit,offset=offset)

@router.post('/conversations',status_code=201)
async def create_conversation(body:ConversationCreate, service:ConversationService=Depends(get_conversations),
                              tenant:str=Depends(tenant_id)):
    return await service.create(tenant,body.title)

@router.get('/conversations/{conversation_id}')
async def get_conversation(conversation_id:str, service:ConversationService=Depends(get_conversations),
                           tenant:str=Depends(tenant_id)):
    try: return await service.get(tenant,conversation_id)
    except ConversationNotFound: raise HTTPException(status_code=404,detail='Conversation not found')

@router.patch('/conversations/{conversation_id}')
async def rename_conversation(conversation_id:str, body:ConversationRename,
                              service:ConversationService=Depends(get_conversations), tenant:str=Depends(tenant_id)):
    try: return await service.rename(tenant,conversation_id,body.title)
    except ConversationNotFound: raise HTTPException(status_code=404,detail='Conversation not found')
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc))

@router.delete('/conversations/{conversation_id}')
async def delete_conversation(conversation_id:str, service:ConversationService=Depends(get_conversations),
                              tenant:str=Depends(tenant_id)):
    try: await service.delete(tenant,conversation_id)
    except ConversationNotFound: raise HTTPException(status_code=404,detail='Conversation not found')
    return {'deleted':True,'conversation_id':conversation_id}

@router.post('/conversations/{conversation_id}/messages',dependencies=[Depends(rate_limit)])
async def add_conversation_message(conversation_id:str, body:ChatMessageRequest,
                                   request:Request, service:ConversationService=Depends(get_conversations),
                                   tenant:str=Depends(tenant_id)):
    try: result=await service.add_message(tenant,conversation_id,body)
    except ConversationNotFound: raise HTTPException(status_code=404,detail='Conversation not found')
    except Exception as exc:
        error=_conversation_error(exc)
        raise error from exc
    REQUESTS.labels(status='success',cache='hit' if result['execution'].get('cache_hit') else 'miss').inc()
    return result

# ---------------------------- Request history ----------------------------
# Background generations keep running if the browser disconnects, so the answer is still stored.
_stream_tasks: set[asyncio.Task]=set()

def _sse(event: str, data) -> str:
    return f'event: {event}\ndata: {json.dumps(jsonable_encoder(data),ensure_ascii=False)}\n\n'

@router.post('/conversations/{conversation_id}/messages/stream',dependencies=[Depends(rate_limit)])
async def stream_conversation_message(conversation_id:str, body:ChatMessageRequest,
                                      service:ConversationService=Depends(get_conversations),
                                      tenant:str=Depends(tenant_id)):
    """Server-Sent Events: ``model`` (chosen model), ``token`` (text delta), ``reset`` (discard partial
    text before a fallback), then exactly one ``done`` (same payload as the non-streaming endpoint) or
    ``error`` (``status`` plus the same ``detail`` the non-streaming endpoint would return)."""
    try: await service.get(tenant,conversation_id)
    except ConversationNotFound: raise HTTPException(status_code=404,detail='Conversation not found')
    queue: asyncio.Queue=asyncio.Queue()

    async def generate():
        with token_sink(queue.put_nowait):
            try:
                result=await service.add_message(tenant,conversation_id,body)
                REQUESTS.labels(status='success',cache='hit' if result['execution'].get('cache_hit') else 'miss').inc()
                queue.put_nowait({'type':'done','data':result})
            except ConversationNotFound:
                queue.put_nowait({'type':'error','status':404,'detail':'Conversation not found'})
            except Exception as exc:
                error=_conversation_error(exc)
                queue.put_nowait({'type':'error','status':error.status_code,'detail':error.detail})

    task=asyncio.create_task(generate()); _stream_tasks.add(task); task.add_done_callback(_stream_tasks.discard)

    async def events():
        while True:
            event=await queue.get()
            kind=event.pop('type')
            if kind=='done': yield _sse('done',event['data']); return
            if kind=='error': yield _sse('error',event); return
            yield _sse(kind,event)

    return StreamingResponse(events(),media_type='text/event-stream',
                             headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})

@router.post('/compare',dependencies=[Depends(rate_limit)])
async def compare(body:CompareRequest, service:QueryService=Depends(get_service), tenant:str=Depends(tenant_id)):
    """Answer one question with each configured model; every call is budgeted and recorded as usual."""
    if len(body.query)>get_settings().request_max_chars:
        raise HTTPException(status_code=422,detail='Query exceeds configured size limit')
    return await compare_models(service,body.query,tenant)

@router.get('/requests/options')
async def request_options(tenant:str=Depends(tenant_id)):
    return await request_filter_options(tenant)

@router.get('/requests')
async def requests_list(tenant:str=Depends(tenant_id),
                        search:str|None=Query(default=None,max_length=500),
                        model:str|None=Query(default=None,max_length=128),
                        provider:str|None=Query(default=None,max_length=64),
                        status:str|None=Query(default=None,max_length=32),
                        cache_result:str|None=Query(default=None,max_length=16),
                        date_from:str|None=Query(default=None,max_length=64),
                        date_to:str|None=Query(default=None,max_length=64),
                        conversation_id:str|None=Query(default=None,max_length=36),
                        limit:int=Query(default=25,ge=1,le=100), offset:int=Query(default=0,ge=0)):
    try:
        return await list_requests(tenant,limit=limit,offset=offset,search=search,model=model,
            provider=provider,status=status,cache_result=cache_result,date_from=date_from,
            date_to=date_to,conversation_id=conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422,detail=str(exc))

@router.get('/requests/{request_id}')
async def request_detail(request_id:str, tenant:str=Depends(tenant_id)):
    row=await get_request(tenant,request_id)
    if row is None: raise HTTPException(status_code=404,detail='Request not found')
    return row

# ---------------------------- Providers and system ----------------------------
def _safe_provider_config(request:Request) -> dict:
    service=request.app.state.query_service; cfg=get_settings(); router_models=ModelRouter().models()
    profiles={'small':cfg.small_model,'large':cfg.large_model}
    for model in router_models:
        model['role']=next((role for role,name in profiles.items() if name==model['name']),'custom')
    return {'provider':cfg.llm_provider,'provider_class':type(service.provider.impl).__name__,
        'mode':getattr(service.provider,'mode','unknown'),
        'api_base':cfg.llm_api_base,'api_key_configured':bool(cfg.llm_api_key),
        'models':router_models,'routing':{'default_strategy':'rules','quality_options':['economy','balanced','high'],
            'fallback_model':cfg.large_model if cfg.large_model!=cfg.small_model else None,
            'request_quality_controls_router':True},
        'pricing_version':cfg.pricing_version,'semantic_cache_policy':service.cache.policy_status(),
        'note':'API keys are read only from backend configuration and are never returned by this endpoint.'}

@router.get('/providers')
async def providers(request:Request):
    payload=_safe_provider_config(request)
    payload['health']=await ProviderHealth().check()
    return payload

@router.post('/providers/test',dependencies=[Depends(rate_limit)])
async def test_provider(tenant:str=Depends(tenant_id)):
    return await ProviderHealth().check(force=True)

@router.get('/system/info')
async def system_info(request:Request):
    cfg=get_settings(); service=request.app.state.query_service
    database=cfg.database_url.split('://',1)[0]
    return {'app_name':cfg.app_name,'environment':cfg.environment,'database_driver':database,
        'redis_enabled':cfg.redis_enabled,'cache_enabled':cfg.cache_enabled,'cache_ttl_seconds':cfg.cache_ttl_seconds,
        'semantic_threshold':cfg.semantic_threshold,'semantic_cache_policy':service.cache.policy_status(),
        'embedding':service.cache.embeddings.status(),'pricing_version':cfg.pricing_version,
        'rate_limit_per_minute':cfg.rate_limit_per_minute,'request_timeout_seconds':cfg.request_timeout_seconds,
        'conversation_context_messages':cfg.conversation_context_messages,
        'conversation_context_max_chars':cfg.conversation_context_max_chars,
        'tenant_header':cfg.tenant_header,
        'provider':{k:_safe_provider_config(request)[k] for k in ('provider','provider_class','mode','api_key_configured')}}

# ---------------------------- Budget management ----------------------------
async def _budget_manager_payload(tenant:str) -> dict:
    policy=BudgetPolicy(); config=await policy.get_config(tenant)
    stats=await BudgetLedger().stats(tenant)
    cap=await policy.monthly_cap(tenant)
    period=BudgetLedger.current_period()
    async with session_factory()() as session:
        rejections=(await session.execute(select(RequestEvent).where(
            RequestEvent.tenant_id==tenant,RequestEvent.status=='budget_exceeded')
            .order_by(RequestEvent.timestamp.desc()).limit(20))).scalars().all()
        rejection_count=int((await session.execute(select(func.count(RequestEvent.id)).where(
            RequestEvent.tenant_id==tenant,RequestEvent.status=='budget_exceeded'))).scalar() or 0)
    spent=float(stats.get('spent_estimated_usd',0.0))
    return {**stats,'period':period,'config':config,'effective_monthly_cap_usd':cap,
        'per_request_max_cost_usd':config.get('max_cost_usd_per_request'),
        'utilization':(spent/cap if cap and cap>0 else None),
        'remaining_estimated_usd':(max(0.0,cap-spent-float(stats.get('outstanding_reserved_usd',0.0))) if cap is not None else None),
        'budget_rejection_events':rejection_count,
        'recent_budget_rejections':[request_payload(row) for row in rejections],
        'reconciliation_failures_process_total':int(BUDGET_RECONCILIATION_FAILURES._value.get())}

@router.get('/budget')
async def budget_manager(tenant:str=Depends(tenant_id)):
    return await _budget_manager_payload(tenant)

@router.put('/budget/config')
async def update_budget_config(body:BudgetConfigUpdate, tenant:str=Depends(tenant_id)):
    try:
        await BudgetPolicy().update_config(tenant,budget_enabled=body.budget_enabled,
            monthly_budget_usd=body.monthly_budget_usd,max_cost_usd_per_request=body.max_cost_usd_per_request)
    except ValueError as exc:
        raise HTTPException(status_code=422,detail=str(exc))
    return await _budget_manager_payload(tenant)

@router.get('/budget/stats')
async def budget_stats(tenant:str=Depends(tenant_id)):
    return {**await BudgetLedger().stats(tenant),
            'reconciliation_failures_process_total':int(BUDGET_RECONCILIATION_FAILURES._value.get())}

@router.delete('/cache/{cache_id}')
async def invalidate(cache_id:str, cache:SemanticCache=Depends(get_cache), tenant:str=Depends(tenant_id)):
    if not await cache.invalidate(cache_id,tenant): raise HTTPException(status_code=404,detail='Cache entry not found')
    return {'invalidated':True,'cache_id':cache_id}

@router.get('/models')
async def models(): return {'models':ModelRouter().models(),'provider':get_settings().llm_provider}

async def _tenant_rows(tenant:str):
    async with session_factory()() as db:
        return (await db.execute(select(RequestEvent).where(RequestEvent.tenant_id==tenant).order_by(RequestEvent.timestamp.desc()))).scalars().all()

@router.get('/metrics')
async def metrics(tenant:str=Depends(tenant_id)):
    rows=await _tenant_rows(tenant); costs=sum(r.estimated_cost_usd for r in rows); actual=[r.actual_cost_usd for r in rows if r.actual_cost_usd is not None]; hits=sum(r.cache_hit for r in rows); lat=[r.total_ms for r in rows]
    return {'requests':len(rows),'estimated_cost_usd':costs,'actual_cost_usd':sum(actual) if actual else None,'actual_cost_coverage_requests':len(actual),'estimated_savings_usd':sum(r.estimated_savings_usd for r in rows),'cache_hits':hits,'cache_misses':len(rows)-hits,'hit_rate':hits/len(rows) if rows else 0,'avg_latency_ms':sum(lat)/len(lat) if lat else 0,'p95_latency_ms':sorted(lat)[int(.95*(len(lat)-1))] if lat else 0,'error_rate':sum(r.status!='success' for r in rows)/len(rows) if rows else 0,'measurement':'estimated cost uses configured prices; actual cost includes only provider-reported USD amounts; savings is an estimate'}

@router.get('/analytics')
async def analytics(request:Request,tenant:str=Depends(tenant_id)):
    rows=await _tenant_rows(tenant); successful=[r for r in rows if r.status=='success']; hits=[r for r in successful if r.cache_hit]; llm=[r for r in successful if not r.cache_hit]
    latency=sorted(r.total_ms for r in successful); model_usage=defaultdict(lambda:{'requests':0,'cost_usd':0.0}); provider_usage=defaultdict(lambda:{'requests':0,'estimated_cost_usd':0.0})
    buckets={}; days={}; status_counts=defaultdict(int)
    for r in rows: status_counts[r.status]+=1
    for r in llm:
        profile=model_usage[r.model or 'unknown']; profile['requests']+=1; profile['cost_usd']+=r.estimated_cost_usd
        profile['estimated_cost_usd']=profile.get('estimated_cost_usd',0.0)+r.estimated_cost_usd
        profile['latency_ms_total']=profile.get('latency_ms_total',0.0)+r.total_ms
        if r.actual_cost_usd is not None: profile['actual_cost_usd']=profile.get('actual_cost_usd',0.0)+r.actual_cost_usd
        provider=provider_usage[r.provider or 'unknown']; provider['requests']+=1; provider['estimated_cost_usd']+=r.estimated_cost_usd
    for name,profile in model_usage.items():
        profile['avg_latency_ms']=profile['latency_ms_total']/profile['requests'] if profile['requests'] else 0
        profile.pop('latency_ms_total',None)
    for r in successful:
        if not r.timestamp: continue
        hour=r.timestamp.replace(minute=0,second=0,microsecond=0); key=hour.isoformat()
        bucket=buckets.setdefault(key,{'timestamp':key,'requests':0,'cache_hits':0,'latencies':[],'estimated_cost_usd':0.0})
        bucket['requests']+=1; bucket['cache_hits']+=int(r.cache_hit); bucket['latencies'].append(r.total_ms); bucket['estimated_cost_usd']+=r.estimated_cost_usd
        day=(r.timestamp.date().isoformat())
        daily=days.setdefault(day,{'date':day,'requests':0,'cache_hits':0,'latencies':[],'estimated_cost_usd':0.0,
            'input_tokens':0,'output_tokens':0,'estimated_savings_usd':0.0,'cache_savings_usd':0.0,'routing_savings_usd':0.0})
        saved=float(r.estimated_savings_usd or 0.0)
        daily['estimated_savings_usd']+=saved
        daily['cache_savings_usd' if r.cache_hit else 'routing_savings_usd']+=saved
        daily['requests']+=1; daily['cache_hits']+=int(r.cache_hit); daily['latencies'].append(r.total_ms)
        daily['estimated_cost_usd']+=r.estimated_cost_usd; daily['input_tokens']+=int(r.input_tokens or 0)
        daily['output_tokens']+=int(r.output_tokens or 0)
    aggregates=[]
    for bucket in sorted(buckets.values(),key=lambda b:b['timestamp'],reverse=True)[:6]:
        values=bucket.pop('latencies'); bucket['cache_hit_rate']=bucket['cache_hits']/bucket['requests'] if bucket['requests'] else 0
        bucket['avg_latency_ms']=sum(values)/len(values) if values else 0; aggregates.append(bucket)
    daily_series=[]
    for item in sorted(days.values(),key=lambda b:b['date'],reverse=True)[:30]:
        values=item.pop('latencies'); item['cache_hit_rate']=item['cache_hits']/item['requests'] if item['requests'] else 0
        item['avg_latency_ms']=sum(values)/len(values) if values else 0; daily_series.append(item)
    actual=[r.actual_cost_usd for r in llm if r.actual_cost_usd is not None]
    cache_stats=await request.app.state.query_service.cache.stats(tenant)
    budget=await BudgetLedger().stats(tenant)
    unknown_pricing=sum('conservative_max_configured_rates_unknown_provider_model' in (r.pricing_rule or '') for r in rows)
    missing_usage=sum(r.usage_source in {'estimated','mixed'} for r in llm)
    safety={key:cache_stats.get(key,0) for key in ('exact_hits','semantic_hits','intent_rejected','validator_rejected','validator_errors','semantic_disabled')}
    exact_hits=sum(1 for r in hits if r.cache_type=='exact')
    semantic_hits=sum(1 for r in hits if r.cache_type=='semantic')
    cache_analytics={**safety,'exact_hits':exact_hits,'semantic_hits':semantic_hits,
        'cache_hits':len(hits),'cache_misses':len(llm),
        'cache_hit_rate':len(hits)/len(successful) if successful else 0,
        'entries':cache_stats.get('entries',0),'backend':('redis' if cache_stats.get('redis_available') else 'in_process'),
        'redis_state':cache_stats.get('redis_state'),'scope':cache_stats.get('statistics_scope'),
        'semantic_cache_policy':cache_stats.get('semantic_cache_policy')}
    total_cost=sum(r.estimated_cost_usd for r in llm)
    cache_savings=sum(float(r.estimated_savings_usd or 0.0) for r in hits)
    routing_savings=sum(float(r.estimated_savings_usd or 0.0) for r in llm)
    baseline_cost=total_cost+cache_savings+routing_savings
    savings_summary={'baseline_model':get_settings().large_model,'baseline_cost_usd':baseline_cost,
        'actual_estimated_cost_usd':total_cost,'total_savings_usd':cache_savings+routing_savings,
        'cache_savings_usd':cache_savings,'routing_savings_usd':routing_savings,
        'savings_percent':100*(cache_savings+routing_savings)/baseline_cost if baseline_cost>0 else 0.0}
    return {'savings':savings_summary,'total_requests':len(rows),'successful_requests':len(successful),'failed_requests':len(rows)-len(successful),
        'status_counts':dict(status_counts),'total_llm_cost_usd':sum(r.estimated_cost_usd for r in llm),
        'estimated_cost_usd':sum(r.estimated_cost_usd for r in llm),'actual_cost_usd':sum(actual) if actual else None,
        'actual_cost_coverage_requests':len(actual),'estimated_savings_usd':sum(r.estimated_savings_usd for r in successful),
        'savings_label':'estimate_vs_configured_large_model_baseline','cache_hits':len(hits),'cache_misses':len(llm),
        'cache_hit_rate':len(hits)/len(successful) if successful else 0,'cache_precision':None,
        'cache_precision_note':'Not measured without labeled online evaluation data.',
        'avg_latency_ms':sum(latency)/len(latency) if latency else 0,
        'p50_latency_ms':latency[int(.5*(len(latency)-1))] if latency else 0,
        'p95_latency_ms':latency[int(.95*(len(latency)-1))] if latency else 0,
        'error_rate':sum(r.status!='success' for r in rows)/len(rows) if rows else 0,
        'total_input_tokens':sum(int(r.input_tokens or 0) for r in rows),
        'total_output_tokens':sum(int(r.output_tokens or 0) for r in rows),
        'total_tokens':sum(int(r.input_tokens or 0)+int(r.output_tokens or 0) for r in rows),
        'model_usage':dict(model_usage),'provider_usage':dict(provider_usage),
        'latest_aggregates':aggregates,'daily':daily_series,
        'recent_requests':[request_payload(r) for r in rows[:20]],
        'semantic_cache_policy':cache_stats.get('semantic_cache_policy'),'cache_safety_counters':safety,
        'cache_analytics':cache_analytics,'budget_accounting':budget,
        'unknown_model_pricing_requests':unknown_pricing,'missing_or_partial_provider_usage_requests':missing_usage,
        'measurement':'estimated cost uses configured prices; actual cost includes only provider-reported USD amounts; savings are estimates'}

@router.get('/benchmarks')
async def benchmarks():
    path=Path('data/benchmark_report.json')
    if not path.exists(): return {'available':False,'message':'Run python scripts/benchmark.py to generate deterministic simulated results.'}
    return json.loads(path.read_text())
