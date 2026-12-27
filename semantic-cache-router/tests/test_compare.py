from fastapi.testclient import TestClient
from app.config import get_settings
from app.main import create_app

HEADERS={'X-Tenant-ID':'compare-test'}


def test_compare_answers_with_each_model_and_records_spend():
    cfg=get_settings()
    with TestClient(create_app()) as client:
        response=client.post('/api/v1/compare',headers=HEADERS,json={'query':'Explain caching briefly'})
        assert response.status_code==200,response.text
        body=response.json()
        assert [r['model'] for r in body['results']]==[cfg.small_model,cfg.large_model]
        assert all(r['status']=='success' and r['answer'] for r in body['results'])
        small,large=body['results']
        assert large['estimated_cost_usd']>small['estimated_cost_usd']>0
        summary=body['summary']
        assert summary['cheapest_model']==cfg.small_model and summary['savings_percent']>0 and summary['cost_ratio']>1
        history=client.get('/api/v1/requests',headers=HEADERS,params={'limit':10}).json()
        assert history['total']==2
        assert {item['model'] for item in history['items']}=={cfg.small_model,cfg.large_model}


def test_compare_respects_tenant_monthly_budget():
    with TestClient(create_app()) as client:
        assert client.put('/api/v1/budget/config',headers=HEADERS,
                          json={'enabled':True,'monthly_budget_usd':0.0000001}).status_code==200
        body=client.post('/api/v1/compare',headers=HEADERS,json={'query':'Explain caching briefly'}).json()
        assert all(r['status']=='budget_exceeded' for r in body['results']) and body['summary'] is None


def test_compare_validates_input():
    with TestClient(create_app()) as client:
        assert client.post('/api/v1/compare',headers=HEADERS,json={'query':''}).status_code==422


def test_analytics_splits_savings_between_cache_and_routing():
    headers={'X-Tenant-ID':'savings-test'}
    with TestClient(create_app()) as client:
        client.post('/api/v1/query',headers=headers,json={'query':'What is a cache?'})
        client.post('/api/v1/query',headers=headers,json={'query':'What is a cache?'})  # exact cache hit
        savings=client.get('/api/v1/analytics',headers=headers).json()['savings']
        daily=client.get('/api/v1/analytics',headers=headers).json()['daily']
    assert savings['baseline_model']==get_settings().large_model
    assert savings['cache_savings_usd']>0 and savings['routing_savings_usd']>0
    assert abs(savings['total_savings_usd']-(savings['cache_savings_usd']+savings['routing_savings_usd']))<1e-12
    assert abs(savings['baseline_cost_usd']-(savings['actual_estimated_cost_usd']+savings['total_savings_usd']))<1e-12
    assert 0<savings['savings_percent']<=100
    assert abs(sum(d['estimated_savings_usd'] for d in daily)-savings['total_savings_usd'])<1e-12
