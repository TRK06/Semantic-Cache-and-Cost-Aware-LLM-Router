"""The chat must return the model's real answer, and never pass placeholders off as one."""
import json
import httpx

REAL_ASYNC_CLIENT=httpx.AsyncClient
import pytest
from fastapi.testclient import TestClient
from app.config import get_settings
from app.llm import provider as provider_module
from app.llm.provider import MockProvider, is_local_api_base
from app.main import create_app
from app.services.provider_health import ProviderHealth

HEADERS={'X-Tenant-ID':'answers-test'}


@pytest.fixture
def fake_llm(monkeypatch):
    """Route the provider's HTTP calls to an in-process OpenAI-compatible server."""
    seen=[]
    state={'status':200}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if state['status']!=200: return httpx.Response(state['status'],json={'error':'nope'})
        if request.url.path.endswith('/models'): return httpx.Response(200,json={'data':[]})
        body=json.loads(request.content)
        question=body['messages'][-1]['content']
        return httpx.Response(200,json={'model':body['model'],
            'choices':[{'message':{'content':f'Real answer to: {question}'}}],
            'usage':{'prompt_tokens':12,'completion_tokens':7}})

    monkeypatch.setattr(provider_module.httpx,'AsyncClient',
                        lambda **kwargs: REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler),**kwargs))
    ProviderHealth._cache.clear()
    yield seen,state
    ProviderHealth._cache.clear()


def _configure(monkeypatch, *, provider='openai', key=None, base='https://llm.example.test/v1'):
    cfg=get_settings()
    monkeypatch.setattr(cfg,'llm_provider',provider)
    monkeypatch.setattr(cfg,'llm_api_key',key)
    monkeypatch.setattr(cfg,'llm_api_base',base)


def test_chat_returns_the_models_actual_answer(monkeypatch,fake_llm):
    seen,_=fake_llm
    _configure(monkeypatch,key='test-key-not-real')
    with TestClient(create_app()) as client:
        cid=client.post('/api/v1/conversations',headers=HEADERS,json={}).json()['id']
        reply=client.post(f'/api/v1/conversations/{cid}/messages',headers=HEADERS,
                          json={'query':'What is the capital of France?','use_cache':False})
        assert reply.status_code==200,reply.text
        message=reply.json()['assistant_message']
        assert message['content']=='Real answer to: What is the capital of France?'
        assert message['execution']['provider']=='openai' and message['execution']['status']=='success'
        direct=client.post('/api/v1/query',headers=HEADERS,json={'query':'Name a prime number','use_cache':False})
        assert direct.status_code==200 and direct.json()['answer']=='Real answer to: Name a prime number'
    generation=[r for r in seen if r.url.path.endswith('/chat/completions')]
    assert generation and generation[0].headers['authorization']=='Bearer test-key-not-real'


def test_local_model_server_needs_no_api_key(monkeypatch,fake_llm):
    seen,_=fake_llm
    _configure(monkeypatch,base='http://localhost:11434/v1')
    with TestClient(create_app()) as client:
        answer=client.post('/api/v1/query',headers=HEADERS,json={'query':'Hello local model','use_cache':False})
        assert answer.status_code==200 and answer.json()['answer']=='Real answer to: Hello local model'
        assert client.get('/api/v1/health').json()['provider_health']['status']=='connected'
    assert all('authorization' not in r.headers for r in seen)


def test_missing_key_is_a_clear_error_not_a_placeholder(monkeypatch,fake_llm):
    seen,_=fake_llm
    _configure(monkeypatch,key=None)
    with TestClient(create_app()) as client:
        cid=client.post('/api/v1/conversations',headers=HEADERS,json={}).json()['id']
        reply=client.post(f'/api/v1/conversations/{cid}/messages',headers=HEADERS,json={'query':'Anything','use_cache':False})
        assert reply.status_code==503
        detail=reply.json()['detail']
        assert detail['code']=='provider_not_configured' and 'LLM_API_KEY' in detail['message']
        health=client.get('/api/v1/health').json()
        assert health['status']=='degraded' and health['provider_health']['status']=='configuration_required'
    assert not seen


def test_rejected_key_is_reported_not_shown_as_connected(monkeypatch,fake_llm):
    _,state=fake_llm
    state['status']=401
    _configure(monkeypatch,key='wrong-key')
    with TestClient(create_app()) as client:
        reply=client.post('/api/v1/query',headers=HEADERS,json={'query':'Anything','use_cache':False})
        assert reply.status_code==503 and 'rejected the API key' in reply.json()['detail']['message']
        provider_health=client.get('/api/v1/health').json()['provider_health']
        assert provider_health['status']!='connected' and provider_health['label']=='API key rejected'


def test_unreachable_provider_is_reported(monkeypatch,fake_llm):
    _configure(monkeypatch,key='k')
    def refuse(request): raise httpx.ConnectError('refused',request=request)
    monkeypatch.setattr(provider_module.httpx,'AsyncClient',
                        lambda **kwargs: REAL_ASYNC_CLIENT(transport=httpx.MockTransport(refuse),**kwargs))
    with TestClient(create_app()) as client:
        reply=client.post('/api/v1/query',headers=HEADERS,json={'query':'Anything','use_cache':False})
        assert reply.status_code==503 and reply.json()['detail']['code']=='provider_unavailable'
        assert client.get('/api/v1/health').json()['provider_health']['status']=='unavailable'


@pytest.mark.asyncio
async def test_mock_reply_says_it_is_not_a_real_answer():
    result=await MockProvider().generate('What is 2 + 2?','gpt-4o-mini')
    assert 'not a real answer' in result.answer and 'LLM_PROVIDER=openai' in result.answer
    assert (await MockProvider().generate('hi there','m')).answer.startswith('Hello!')
    assert not (await MockProvider().generate('this is a test','m')).answer.startswith('Hello!')


def test_local_api_base_detection():
    assert is_local_api_base('http://localhost:11434/v1')
    assert is_local_api_base('http://host.docker.internal:1234/v1')
    assert not is_local_api_base('https://api.openai.com/v1')
    assert not is_local_api_base('https://localhost.evil.example/v1')
