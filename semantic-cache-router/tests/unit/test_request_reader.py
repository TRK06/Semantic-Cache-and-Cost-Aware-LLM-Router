"""Request history read helpers: filter parsing, tenant scoping and pagination."""
from datetime import datetime, timedelta, timezone
import uuid
import pytest
from app.database.connection import session_factory
from app.database.models import RequestEvent
from app.services import request_reader
from app.services.request_reader import get_request, list_requests, request_filter_options


def test_parse_timestamp_accepts_dates_datetimes_and_z_suffix():
    assert request_reader._parse_timestamp(None) is None
    assert request_reader._parse_timestamp('2026-05-01').date().isoformat()=='2026-05-01'
    parsed=request_reader._parse_timestamp('2026-05-01T10:30:00Z')
    assert parsed.tzinfo is not None and parsed.hour==10


def test_parse_timestamp_rejects_garbage():
    with pytest.raises(ValueError):
        request_reader._parse_timestamp('not-a-date')


def test_unknown_cache_filter_is_rejected():
    with pytest.raises(ValueError):
        request_reader._filters('t',cache_result='sometimes')


async def _add(tenant, *, model='gpt-4o-mini', cache_hit=False, cache_type=None, status='success', age_minutes=0):
    row=RequestEvent(id=str(uuid.uuid4()),tenant_id=tenant,status=status,model=model,provider='mock',
                     cache_hit=cache_hit,cache_type=cache_type,query_preview=f'question for {model}',
                     input_tokens=10,output_tokens=20,estimated_cost_usd=0.001,total_ms=12.0,
                     timestamp=datetime.now(timezone.utc)-timedelta(minutes=age_minutes),routing={'strategy':'rules'})
    async with session_factory()() as session:
        session.add(row); await session.commit()
    return row.id


async def test_list_filters_by_cache_model_and_tenant():
    hit=await _add('alpha',cache_hit=True,cache_type='exact',age_minutes=1)
    await _add('alpha',model='gpt-4o',age_minutes=2)
    await _add('beta')
    everything=await list_requests('alpha')
    assert everything['total']==2 and everything['items'][0]['request_id']==hit  # newest first
    assert [i['request_id'] for i in (await list_requests('alpha',cache_result='exact'))['items']]==[hit]
    assert (await list_requests('alpha',cache_result='miss'))['items'][0]['model']=='gpt-4o'
    assert (await list_requests('alpha',search='GPT-4O-MINI'))['total']==1


async def test_pagination_reports_has_more():
    for minute in range(3):
        await _add('paged',age_minutes=minute)
    first=await list_requests('paged',limit=2)
    second=await list_requests('paged',limit=2,offset=2)
    assert first['has_more'] is True and len(first['items'])==2
    assert second['has_more'] is False and len(second['items'])==1


async def test_get_request_hides_other_tenants_rows():
    request_id=await _add('owner')
    assert (await get_request('owner',request_id))['total_tokens']==30
    assert await get_request('intruder',request_id) is None


async def test_filter_options_are_tenant_scoped_and_sorted():
    await _add('opts',model='gpt-4o'); await _add('opts',model='gpt-4o-mini',status='error')
    await _add('other',model='secret-model')
    options=await request_filter_options('opts')
    assert options=={'models':['gpt-4o','gpt-4o-mini'],'providers':['mock'],'statuses':['error','success']}
