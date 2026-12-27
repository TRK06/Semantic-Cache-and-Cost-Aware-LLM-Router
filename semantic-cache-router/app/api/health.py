from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from prometheus_client import generate_latest
from sqlalchemy import text
from app.monitoring.metrics import UP
from app.config import get_settings
from app.database.connection import session_factory
from app.services.provider_health import ProviderHealth
from app.core.security import auth_enabled, authenticated_tenant, require_api_key

router=APIRouter()

async def _database_status() -> dict:
    try:
        async with session_factory()() as session:
            await session.execute(text('SELECT 1'))
        return {'component':'database','status':'connected','label':'Connected',
                'detail':'Database responded to SELECT 1.'}
    except Exception as exc:
        return {'component':'database','status':'unavailable','label':'Unavailable',
                'detail':f'Database check failed: {type(exc).__name__}.'}

def _semantic_cache_component(policy: dict) -> dict:
    if policy.get('status')=='disabled_by_default' or policy.get('mode')=='exact_only':
        return {'component':'semantic_cache','status':'disabled','label':'Disabled',
                'detail':'Exact normalized cache is active. Experimental semantic reuse is disabled by configuration.'}
    if policy.get('effective_semantic_enabled'):
        return {'component':'semantic_cache','status':'connected','label':'Connected',
                'detail':'Experimental semantic cache is enabled for this deployment.'}
    return {'component':'semantic_cache','status':'degraded','label':'Degraded',
            'detail':f"Semantic cache policy reports {policy.get('status','degraded')}; exact matches remain available."}

def _embedding_component(embeddings) -> dict:
    status=embeddings.status()
    if status.get('available'):
        return {'component':'embedding_backend','status':'connected','label':'Connected',
                'detail':f"{status.get('backend')} / {status.get('model')} ({status.get('dimensions')} dimensions)."}
    return {'component':'embedding_backend','status':'unavailable','label':'Unavailable',
            'detail':status.get('error') or 'The configured embedding backend is not available.'}

def _validator_component(policy: dict) -> dict:
    validator=policy.get('semantic_validator') or {}
    enabled=bool(policy.get('validator_required'))
    if not enabled:
        return {'component':'semantic_validator','status':'disabled','label':'Disabled',
                'detail':'Second-stage semantic validation is disabled; exact matches remain available.'}
    if validator.get('available'):
        return {'component':'semantic_validator','status':'connected','label':'Connected',
                'detail':f"Validator model {validator.get('model','configured')} is available."}
    return {'component':'semantic_validator','status':'unavailable','label':'Unavailable',
            'detail':validator.get('error') or 'Semantic validation was enabled but the validator is unavailable; semantic reuse fails closed.'}

async def system_health(request: Request) -> dict:
    service=request.app.state.query_service
    embeddings=service.cache.embeddings
    cfg=get_settings()
    policy=service.cache.policy_status()
    provider=await ProviderHealth().check()
    database=await _database_status()
    redis_status=('connected' if service.cache.redis_ok else service.cache.redis_state) if cfg.redis_enabled else 'disabled'
    redis_component={'component':'redis','status':('connected' if redis_status=='connected' else ('disabled' if redis_status=='disabled' else 'unavailable')),
        'label':('Connected' if redis_status=='connected' else ('Disabled' if redis_status=='disabled' else 'Unavailable')),
        'detail':('Redis vector store connected.' if redis_status=='connected' else
                  ('Redis is disabled; the in-process cache fallback is active.' if redis_status=='disabled' else
                   (service.cache.redis_error or 'Redis vector store is unavailable.')))}
    provider_component={'component':'llm_provider','status':provider['status'],'label':provider['label'],
                        'detail':provider['detail'],'provider':provider['provider'],'mode':provider['mode']}
    components=[{'component':'fastapi','status':'connected','label':'Connected','detail':'FastAPI application is responding.'},
        database,redis_component,_embedding_component(embeddings),_validator_component(policy),
        _semantic_cache_component(policy),provider_component,
        {'component':'analytics_api','status':'connected','label':'Connected','detail':'Analytics endpoint is served by this backend.'}]
    healthy=(database['status']=='connected' and provider['status']=='connected' and
             redis_component['status'] in {'connected','disabled'} and
             (not policy.get('configured_enabled') or embeddings.available) and
             (not policy.get('validator_required') or bool((policy.get('semantic_validator') or {}).get('available'))))
    return {'status':'ok' if healthy else 'degraded','database':'connected' if database['status']=='connected' else 'unavailable',
        'database_status':database['status'],'redis':redis_status,
        'embedding_backend':embeddings.backend,'embedding':embeddings.status(),'embedding_error':embeddings.error,
        'provider':type(service.provider.impl).__name__,'provider_mode':provider['mode'],
        'provider_health':provider,'semantic_cache_policy':policy,'semantic_validator':policy['semantic_validator'],
        'components':components,'analytics_api':'connected','checked_at':provider.get('checked_at')}

@router.get('/health')
@router.get('/api/v1/health')
async def health(request:Request):
    payload=await system_health(request)
    UP.set(1 if payload['status']=='ok' else 0)
    if auth_enabled():
        # Load balancers get liveness without a key; component details (provider, Redis errors,
        # models, cache policy) are only shown to authenticated callers.
        try: authenticated_tenant(request)
        except HTTPException: return {'status':payload['status']}
    return payload

@router.get('/api/v1/system/health',dependencies=[Depends(require_api_key)])
async def rich_health(request:Request):
    return await system_health(request)

@router.get('/metrics')
async def prometheus_metrics():
    return Response(generate_latest(),media_type='text/plain; version=0.0.4; charset=utf-8')
