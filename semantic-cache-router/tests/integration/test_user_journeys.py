"""End-to-end journeys through the HTTP API, the way the dashboard uses it."""
from fastapi.testclient import TestClient
from app.main import create_app

HEADERS={'X-Tenant-ID':'journey'}


def test_cache_lifecycle_miss_hit_invalidate_miss():
    with TestClient(create_app()) as client:
        body={'query':'How does the cache lifecycle work?','metadata':{'product':'docs'}}
        first=client.post('/api/v1/query',headers=HEADERS,json=body).json()
        second=client.post('/api/v1/query',headers=HEADERS,json=body).json()
        assert first['cache_hit'] is False and first['estimated_cost_usd']>0
        assert second['cache_hit'] is True and second['cache_type']=='exact'
        assert second['estimated_cost_usd']==0 and second['estimated_savings_usd']>0

        # Metadata is part of the cache key: a different product must not reuse the answer.
        other=client.post('/api/v1/query',headers=HEADERS,json={**body,'metadata':{'product':'billing'}}).json()
        assert other['cache_hit'] is False

        entries=client.get('/api/v1/cache/entries',headers=HEADERS).json()
        assert entries['total']>=1
        match=client.post('/api/v1/cache/search',headers=HEADERS,json=body).json()['matches'][0]
        assert client.delete(f"/api/v1/cache/{match['cache_id']}",headers=HEADERS).status_code==200
        assert client.post('/api/v1/query',headers=HEADERS,json=body).json()['cache_hit'] is False

        history=client.get('/api/v1/requests',headers=HEADERS,params={'cache_result':'hit'}).json()
        assert history['total']==1 and history['items'][0]['request_id']==second['request_id']


def test_budget_configuration_is_enforced_on_queries():
    with TestClient(create_app()) as client:
        tight=client.put('/api/v1/budget/config',headers=HEADERS,
                         json={'budget_enabled':True,'monthly_budget_usd':50,'max_cost_usd_per_request':1e-9})
        assert tight.status_code==200 and tight.json()['per_request_max_cost_usd']==1e-9
        blocked=client.post('/api/v1/query',headers=HEADERS,json={'query':'anything at all','use_cache':False})
        assert blocked.status_code==402 and blocked.json()['detail']['code']=='budget_exceeded'
        assert client.get('/api/v1/budget',headers=HEADERS).json()['budget_rejection_events']>=1

        relaxed=client.put('/api/v1/budget/config',headers=HEADERS,
                           json={'budget_enabled':True,'monthly_budget_usd':50,'max_cost_usd_per_request':None})
        assert relaxed.status_code==200
        assert client.post('/api/v1/query',headers=HEADERS,json={'query':'anything at all','use_cache':False}).status_code==200

        bad=client.put('/api/v1/budget/config',headers=HEADERS,json={'monthly_budget_usd':-1})
        assert bad.status_code==422


def test_documented_endpoints_exist_in_openapi_schema():
    """Keeps docs/api_reference.md honest: every documented route must be served."""
    documented={
        ('post','/api/v1/query'),('post','/api/v1/compare'),
        ('post','/api/v1/cache/search'),('get','/api/v1/cache/stats'),('get','/api/v1/cache/entries'),
        ('get','/api/v1/cache/policy'),('delete','/api/v1/cache/{cache_id}'),
        ('get','/api/v1/conversations'),('post','/api/v1/conversations'),
        ('get','/api/v1/conversations/{conversation_id}'),('patch','/api/v1/conversations/{conversation_id}'),
        ('delete','/api/v1/conversations/{conversation_id}'),
        ('post','/api/v1/conversations/{conversation_id}/messages'),
        ('post','/api/v1/conversations/{conversation_id}/messages/stream'),
        ('get','/api/v1/requests'),('get','/api/v1/requests/options'),('get','/api/v1/requests/{request_id}'),
        ('get','/api/v1/providers'),('post','/api/v1/providers/test'),('get','/api/v1/models'),
        ('get','/api/v1/metrics'),('get','/api/v1/analytics'),
        ('get','/api/v1/budget'),('put','/api/v1/budget/config'),('get','/api/v1/budget/stats'),
        ('get','/api/v1/system/info'),('get','/api/v1/benchmarks'),
        ('get','/api/v1/health'),('get','/api/v1/system/health'),
    }
    with TestClient(create_app()) as client:
        paths=client.get('/openapi.json').json()['paths']
    served={(method,path) for path,ops in paths.items() for method in ops}
    assert documented<=served, sorted(documented-served)
