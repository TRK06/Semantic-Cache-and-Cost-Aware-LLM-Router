"""Read-side helpers for persisted request telemetry."""
from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import select, func, or_
from app.database.connection import session_factory
from app.database.models import RequestEvent

def _iso(value):
    return value.isoformat() if value else None

def request_payload(row: RequestEvent) -> dict:
    routing=row.routing or {}
    return {
        'request_id':row.id,
        'id':row.id,
        'timestamp':_iso(row.timestamp),
        'status':row.status,
        'error':row.error,
        'query_preview':row.query_preview,
        'provider':row.provider,
        'model':row.model,
        'selected_model':routing.get('selected_model') or row.model,
        'routing_strategy':routing.get('strategy'),
        'routing_reason':routing.get('reason'),
        'routing':routing,
        'fallback_model':routing.get('fallback_model'),
        'cache_hit':bool(row.cache_hit),
        'cache_type':row.cache_type,
        'cache_entry_id':row.cache_entry_id,
        'similarity':row.similarity,
        'semantic_validation_score':row.semantic_validation_score,
        'input_tokens':int(row.input_tokens or 0),
        'output_tokens':int(row.output_tokens or 0),
        'total_tokens':int((row.input_tokens or 0)+(row.output_tokens or 0)),
        'usage_source':row.usage_source,
        'estimated_cost_usd':row.estimated_cost_usd,
        'actual_cost_usd':row.actual_cost_usd,
        'estimated_savings_usd':row.estimated_savings_usd,
        'pricing_version':row.pricing_version,
        'pricing_rule':row.pricing_rule,
        'latency_ms':row.total_ms,
        'embedding_ms':row.embedding_ms,
        'cache_lookup_ms':row.cache_lookup_ms,
        'llm_ms':row.llm_ms,
        'conversation_id':row.conversation_id,
        'cache_explanation':('No new model generation occurred; the answer was served from the cache.'
                             if row.cache_hit else
                             'A model generated a new answer; no cache hit was used.'),
    }

def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    text=value.strip().replace('Z','+00:00')
    try:
        parsed=datetime.fromisoformat(text)
    except ValueError:
        parsed=None
    if parsed is None:
        try:
            parsed=datetime.strptime(text[:10],'%Y-%m-%d')
        except ValueError:
            raise ValueError('Invalid date filter; use an ISO date or datetime')
    return parsed

def _filters(tenant: str, *, search=None, model=None, provider=None, status=None,
             cache_result=None, date_from=None, date_to=None, conversation_id=None):
    filters=[RequestEvent.tenant_id==tenant]
    if search:
        needle=f'%{search.strip().lower()}%'
        filters.append(or_(func.lower(func.coalesce(RequestEvent.query_preview,'')).like(needle),
                           func.lower(func.coalesce(RequestEvent.model,'')).like(needle),
                           func.lower(func.coalesce(RequestEvent.provider,'')).like(needle),
                           func.lower(RequestEvent.id).like(needle)))
    if model:
        filters.append(RequestEvent.model==model)
    if provider:
        filters.append(RequestEvent.provider==provider)
    if status:
        filters.append(RequestEvent.status==status)
    if cache_result:
        value=cache_result.strip().lower()
        if value in {'hit','true','cached'}:
            filters.append(RequestEvent.cache_hit.is_(True))
        elif value in {'miss','false'}:
            filters.append(RequestEvent.cache_hit.is_(False))
        elif value in {'exact','semantic'}:
            filters.append(RequestEvent.cache_hit.is_(True)); filters.append(RequestEvent.cache_type==value)
        else:
            raise ValueError('cache_result must be hit, miss, exact or semantic')
    start=_parse_timestamp(date_from); end=_parse_timestamp(date_to)
    if start:
        filters.append(RequestEvent.timestamp>=start)
    if end:
        filters.append(RequestEvent.timestamp<=end)
    if conversation_id:
        filters.append(RequestEvent.conversation_id==conversation_id)
    return filters

async def list_requests(tenant: str, *, limit=25, offset=0, **filters) -> dict:
    limit=max(1,min(100,int(limit))); offset=max(0,int(offset))
    clauses=_filters(tenant,**filters)
    async with session_factory()() as session:
        total=int((await session.execute(select(func.count(RequestEvent.id)).where(*clauses))).scalar() or 0)
        rows=(await session.execute(select(RequestEvent).where(*clauses)
              .order_by(RequestEvent.timestamp.desc()).limit(limit).offset(offset))).scalars().all()
    return {'items':[request_payload(row) for row in rows],'total':total,'limit':limit,'offset':offset,
            'has_more':offset+len(rows)<total}

async def get_request(tenant: str, request_id: str) -> dict | None:
    async with session_factory()() as session:
        row=await session.get(RequestEvent,request_id)
    if row is None or row.tenant_id!=tenant:
        return None
    return request_payload(row)

async def request_filter_options(tenant: str) -> dict:
    async with session_factory()() as session:
        models=(await session.execute(select(RequestEvent.model).where(
            RequestEvent.tenant_id==tenant,RequestEvent.model.is_not(None)).distinct())).scalars().all()
        providers=(await session.execute(select(RequestEvent.provider).where(
            RequestEvent.tenant_id==tenant,RequestEvent.provider.is_not(None)).distinct())).scalars().all()
        statuses=(await session.execute(select(RequestEvent.status).where(
            RequestEvent.tenant_id==tenant).distinct())).scalars().all()
    return {'models':sorted(m for m in models if m),'providers':sorted(p for p in providers if p),
            'statuses':sorted(s for s in statuses if s)}
