"""Live (Server-Sent Events) chat answers."""
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from app.config import get_settings
from app.llm import provider as provider_module
from app.main import create_app
from app.services.provider_health import ProviderHealth

REAL_ASYNC_CLIENT=httpx.AsyncClient
HEADERS={'X-Tenant-ID':'stream-test'}


def parse_sse(text: str) -> list[tuple[str,dict]]:
    events=[]
    for block in text.strip().split('\n\n'):
        lines=dict(line.split(': ',1) for line in block.splitlines() if ': ' in line)
        if 'event' in lines: events.append((lines['event'],json.loads(lines['data'])))
    return events


def stream(client, cid, query, **extra):
    response=client.post(f'/api/v1/conversations/{cid}/messages/stream',headers=HEADERS,
                         json={'query':query,'use_cache':False,**extra})
    return response, parse_sse(response.text)


def new_conversation(client):
    return client.post('/api/v1/conversations',headers=HEADERS,json={}).json()['id']


def test_mock_answer_streams_token_by_token_and_is_stored():
    with TestClient(create_app()) as client:
        cid=new_conversation(client)
        response,events=stream(client,cid,'What is semantic caching?')
        assert response.status_code==200 and response.headers['content-type'].startswith('text/event-stream')
        kinds=[kind for kind,_ in events]
        assert kinds[0]=='model' and kinds[-1]=='done' and kinds.count('token')>5
        streamed=''.join(data['text'] for kind,data in events if kind=='token')
        done=events[-1][1]
        assert streamed==done['assistant_message']['content']
        assert done['execution']['status']=='success'
        stored=client.get(f'/api/v1/conversations/{cid}',headers=HEADERS).json()['messages']
        assert [m['role'] for m in stored]==['user','assistant'] and stored[1]['content']==streamed


def test_unknown_conversation_is_404_before_streaming():
    with TestClient(create_app()) as client:
        response=client.post('/api/v1/conversations/missing/messages/stream',headers=HEADERS,json={'query':'hi'})
        assert response.status_code==404


@pytest.fixture
def openai_stream(monkeypatch):
    calls=[]
    state={'fail_models':set()}

    def handler(request: httpx.Request) -> httpx.Response:
        body=json.loads(request.content); calls.append(body)
        if body['model'] in state['fail_models']: return httpx.Response(500,json={'error':'boom'})
        chunks=[{'model':body['model'],'choices':[{'delta':{'content':piece}}]} for piece in ['The capital ','of France ','is Paris.']]
        chunks.append({'model':body['model'],'choices':[],'usage':{'prompt_tokens':11,'completion_tokens':6}})
        sse=''.join(f'data: {json.dumps(c)}\n\n' for c in chunks)+'data: [DONE]\n\n'
        return httpx.Response(200,headers={'content-type':'text/event-stream'},content=sse.encode())

    monkeypatch.setattr(provider_module.httpx,'AsyncClient',
                        lambda **kwargs: REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler),**kwargs))
    cfg=get_settings()
    monkeypatch.setattr(cfg,'llm_provider','openai')
    monkeypatch.setattr(cfg,'llm_api_key','test-key-not-real')
    monkeypatch.setattr(cfg,'llm_api_base','https://llm.example.test/v1')
    ProviderHealth._cache.clear()
    yield calls,state
    ProviderHealth._cache.clear()


def test_openai_compatible_stream_is_relayed_with_provider_usage(openai_stream):
    calls,_=openai_stream
    with TestClient(create_app()) as client:
        cid=new_conversation(client)
        _,events=stream(client,cid,'What is the capital of France?')
    tokens=[data['text'] for kind,data in events if kind=='token']
    assert tokens==['The capital ','of France ','is Paris.']
    done=events[-1][1]
    assert done['assistant_message']['content']=='The capital of France is Paris.'
    assert done['execution']['input_tokens']==11 and done['execution']['output_tokens']==6
    assert done['execution']['usage_source']=='provider'
    assert calls[0]['stream'] is True


def test_fallback_resets_partial_text(openai_stream):
    _,state=openai_stream
    cfg=get_settings()
    with TestClient(create_app()) as client:
        cid=new_conversation(client)
        # Fail whichever model the router picks first; the other one answers.
        first=stream(client,cid,'Warm up')[1][0][1]['model']
        state['fail_models']={first}
        _,events=stream(client,cid,'What is the capital of France?')
    kinds=[kind for kind,_ in events]
    assert 'reset' in kinds and kinds[-1]=='done'
    after_reset=kinds[kinds.index('reset'):]
    assert after_reset[1]=='model' and events[kinds.index('reset')+1][1]['model']!=first
    assert events[-1][1]['assistant_message']['content']=='The capital of France is Paris.'
    assert {cfg.small_model,cfg.large_model}>={first}


def test_provider_error_arrives_as_error_event(monkeypatch):
    cfg=get_settings()
    monkeypatch.setattr(cfg,'llm_provider','openai')
    monkeypatch.setattr(cfg,'llm_api_key',None)
    monkeypatch.setattr(cfg,'llm_api_base','https://llm.example.test/v1')
    with TestClient(create_app()) as client:
        cid=new_conversation(client)
        _,events=stream(client,cid,'Anything')
    assert [kind for kind,_ in events][-1]=='error'
    error=events[-1][1]
    assert error['status']==503 and error['detail']['code']=='provider_not_configured'
