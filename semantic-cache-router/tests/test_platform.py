from fastapi.testclient import TestClient
from app.main import create_app

HEADERS={'X-Tenant-ID':'platform-test'}

def _create_conversation(client, title=None):
    response=client.post('/api/v1/conversations',headers=HEADERS,json={'title':title} if title else {})
    assert response.status_code==201
    return response.json()

def test_conversation_persistence_chat_and_tenant_isolation():
    with TestClient(create_app()) as client:
        conversation=_create_conversation(client)
        cid=conversation['id']
        first=client.post(f'/api/v1/conversations/{cid}/messages',headers=HEADERS,
            json={'query':'Explain semantic caching in one paragraph.','quality':'balanced'})
        assert first.status_code==200,first.text
        payload=first.json()
        assert payload['assistant_message']['role']=='assistant'
        execution=payload['assistant_message']['execution']
        assert execution['provider']=='mock' and execution['status']=='success'
        assert execution['cache_hit'] is False
        assert payload['user_message']['content']=='Explain semantic caching in one paragraph.'
        assert payload['conversation']['message_count']==2

        follow_up=client.post(f'/api/v1/conversations/{cid}/messages',headers=HEADERS,
            json={'query':'Give me a concrete example.','quality':'balanced'})
        assert follow_up.status_code==200,follow_up.text
        follow_execution=follow_up.json()['assistant_message']['execution']
        assert follow_execution['conversation_context']['included'] is True
        assert follow_execution['conversation_context']['cache_bypassed_for_context'] is True

        loaded=client.get(f'/api/v1/conversations/{cid}',headers=HEADERS)
        assert loaded.status_code==200
        assert [item['role'] for item in loaded.json()['messages']]==['user','assistant','user','assistant']

        renamed=client.patch(f'/api/v1/conversations/{cid}',headers=HEADERS,json={'title':'Cache deep dive'})
        assert renamed.status_code==200 and renamed.json()['title']=='Cache deep dive'
        assert client.get(f'/api/v1/conversations/{cid}',headers={'X-Tenant-ID':'someone-else'}).status_code==404
        assert client.delete(f'/api/v1/conversations/{cid}',headers={'X-Tenant-ID':'someone-else'}).status_code==404

        history=client.get('/api/v1/requests',headers=HEADERS,params={'conversation_id':cid,'limit':10})
        assert history.status_code==200 and history.json()['total']==2
        request_id=history.json()['items'][0]['request_id']
        detail=client.get(f'/api/v1/requests/{request_id}',headers=HEADERS)
        assert detail.status_code==200
        assert detail.json()['provider']=='openai' and detail.json()['query_preview']=='Give me a concrete example.'
        assert detail.json()['cache_explanation'].startswith('A model generated')
        assert client.get(f'/api/v1/requests/{request_id}',headers={'X-Tenant-ID':'other'}).status_code==404

        assert client.delete(f'/api/v1/conversations/{cid}',headers=HEADERS).status_code==200
        assert client.get(f'/api/v1/conversations/{cid}',headers=HEADERS).status_code==404

def test_repeated_first_message_uses_exact_cache_in_new_conversation():
    with TestClient(create_app()) as client:
        query='What is an exact cache hit?'
        first_conv=_create_conversation(client)
        first=client.post(f"/api/v1/conversations/{first_conv['id']}/messages",headers=HEADERS,
            json={'query':query}).json()
        assert first['assistant_message']['execution']['cache_hit'] is False
        second_conv=_create_conversation(client)
        second=client.post(f"/api/v1/conversations/{second_conv['id']}/messages",headers=HEADERS,
            json={'query':query}).json()
        execution=second['assistant_message']['execution']
        assert execution['cache_hit'] is True and execution['cache_type']=='exact'
        assert execution['input_tokens']==0 and execution['output_tokens']==0
        assert execution['cache_entry_id']
        entries=client.get('/api/v1/cache/entries',headers=HEADERS).json()
        assert entries['total']>=1 and any(item['cache_id']==execution['cache_entry_id'] for item in entries['items'])
        filtered=client.get('/api/v1/requests',headers=HEADERS,params={'cache_result':'exact'}).json()
        assert filtered['total']>=1
        analytics=client.get('/api/v1/analytics',headers=HEADERS).json()
        assert analytics['cache_analytics']['exact_hits']==1
        assert analytics['cache_analytics']['semantic_hits']==0
        assert analytics['cache_analytics']['cache_hits']==1

def test_budget_configuration_is_enforced_and_tenant_scoped():
    with TestClient(create_app()) as client:
        initial=client.get('/api/v1/budget',headers=HEADERS)
        assert initial.status_code==200
        assert 'config' in initial.json() and 'spent_estimated_usd' in initial.json()
        updated=client.put('/api/v1/budget/config',headers=HEADERS,
            json={'budget_enabled':True,'monthly_budget_usd':0.000001,'max_cost_usd_per_request':None})
        assert updated.status_code==200
        assert updated.json()['config']['monthly_budget_usd']==0.000001
        rejected=client.post('/api/v1/query',headers=HEADERS,
            json={'query':'unique budget rejection test question','use_cache':False})
        assert rejected.status_code==402 and rejected.json()['detail']['code']=='budget_exceeded'
        budget=client.get('/api/v1/budget',headers=HEADERS).json()
        assert budget['budget_rejection_events']>=1
        reset=client.put('/api/v1/budget/config',headers=HEADERS,
            json={'budget_enabled':True,'monthly_budget_usd':100.0,'max_cost_usd_per_request':None})
        assert reset.status_code==200

def test_provider_and_system_endpoints_do_not_leak_keys():
    with TestClient(create_app()) as client:
        provider=client.get('/api/v1/providers').json()
        assert provider['provider']=='mock' and provider['mode']=='mock'
        assert provider['api_key_configured'] is False
        assert 'api_key' not in provider or provider.get('api_key') is None
        assert all('input_price_per_million' in model for model in provider['models'])
        test=client.post('/api/v1/providers/test',headers=HEADERS).json()
        assert test['status']=='connected' and test['authenticated_request'] is False
        info=client.get('/api/v1/system/info').json()
        assert info['semantic_cache_policy']['mode']=='exact_only'
        assert 'llm_api_key' not in info
        health=client.get('/api/v1/system/health').json()
        components={item['component']:item for item in health['components']}
        assert components['fastapi']['status']=='connected'
        assert components['database']['status']=='connected'
        assert components['llm_provider']['status']=='connected'
        assert components['redis']['status']=='disabled'
        assert components['semantic_cache']['status']=='disabled'
        assert health['status']=='ok'
        policy=client.get('/api/v1/cache/policy').json()
        assert policy['mode']=='exact_only' and policy['exact_cache_available'] is True

def test_platform_analytics_contains_shared_telemetry_contract():
    with TestClient(create_app()) as client:
        conv=_create_conversation(client)
        client.post(f"/api/v1/conversations/{conv['id']}/messages",headers=HEADERS,
            json={'query':'Analytics contract request','use_cache':False})
        analytics=client.get('/api/v1/analytics',headers=HEADERS).json()
        for key in ('total_requests','successful_requests','failed_requests','estimated_cost_usd',
                    'actual_cost_usd','estimated_savings_usd','cache_hit_rate','avg_latency_ms',
                    'p95_latency_ms','total_input_tokens','total_output_tokens','model_usage',
                    'provider_usage','daily','cache_analytics','recent_requests'):
            assert key in analytics,key
        assert analytics['recent_requests'][0]['provider']=='mock'
        assert analytics['recent_requests'][0]['conversation_id']==conv['id']
