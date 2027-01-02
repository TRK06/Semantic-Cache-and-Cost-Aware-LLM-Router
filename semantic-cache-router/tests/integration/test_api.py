from fastapi.testclient import TestClient
from app.main import create_app

def test_api_query_health_models_and_metrics():
 with TestClient(create_app()) as client:
  health=client.get('/api/v1/health'); assert health.status_code==200 and health.json()['status']=='ok'
  assert health.json()['embedding_backend']=='hash' and health.json()['embedding']['available'] is True
  assert health.json()['semantic_cache_policy']['mode']=='exact_only'
  bad=client.post('/api/v1/query',json={'query':''}); assert bad.status_code==422
  bad_version=client.post('/api/v1/query',json={'query':'version policy','knowledge_base_version':'v1.0'}); assert bad_version.status_code==422
  over_budget=client.post('/api/v1/query',json={'query':'unique over budget request','use_cache':False,'max_cost_usd':1e-12})
  assert over_budget.status_code==402 and over_budget.json()['detail']['code']=='budget_exceeded'
  q=client.post('/api/v1/query',headers={'X-Tenant-ID':'api-test'},json={'query':'What is semantic caching?'}); assert q.status_code==200
  q2=client.post('/api/v1/query',headers={'X-Tenant-ID':'api-test'},json={'query':'What is semantic caching?'}); assert q2.json()['cache_hit']
  scored=client.post('/api/v1/query',headers={'X-Tenant-ID':'api-test'},json={'query':'Compare and evaluate these two approaches','use_cache':False,'routing_strategy':'scoring'}); assert scored.json()['routing']['strategy']=='scoring'
  assert client.get('/api/v1/metrics',headers={'X-Tenant-ID':'api-test'}).json()['requests']>=2
  analytics=client.get('/api/v1/analytics',headers={'X-Tenant-ID':'api-test'}).json()
  assert analytics['total_requests']>=3 and analytics['latest_aggregates']
  assert analytics['model_usage'] and all('requests' in value and 'cost_usd' in value for value in analytics['model_usage'].values())
  assert analytics['semantic_cache_policy']['mode']=='exact_only'
  assert analytics['cache_safety_counters']['exact_hits']>=1
  assert 'outstanding_reserved_usd' in analytics['budget_accounting']
  assert analytics['missing_or_partial_provider_usage_requests']>=0
  cache_stats=client.get('/api/v1/cache/stats',headers={'X-Tenant-ID':'api-test'}).json()
  assert cache_stats['exact_hits']>=1 and cache_stats['semantic_cache_policy']['mode']=='exact_only'
  budget=client.get('/api/v1/budget/stats',headers={'X-Tenant-ID':'api-test'}).json()
  assert budget['outstanding_reserved_usd']==0
  assert client.get('/api/v1/models').status_code==200
  exposition=client.get('/metrics').text
  assert 'scr_cache_lookup_events_total' in exposition
  assert 'api-test' not in exposition and 'What is semantic caching?' not in exposition

def test_cache_invalidation_rejects_other_tenant():
 with TestClient(create_app()) as client:
  headers={'X-Tenant-ID':'owner'}
  response=client.post('/api/v1/query',headers=headers,json={'query':'cache delete me'}).json()
  matches=client.post('/api/v1/cache/search',headers=headers,json={'query':'cache delete me'}).json()['matches']
  assert matches
  cache_id=matches[0]['cache_id']
  assert client.delete('/api/v1/cache/'+cache_id,headers={'X-Tenant-ID':'other'}).status_code==404
  assert client.delete('/api/v1/cache/'+cache_id,headers=headers).status_code==200
