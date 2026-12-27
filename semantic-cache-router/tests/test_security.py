import pytest
from fastapi.testclient import TestClient
from app.config import Settings, get_settings
from app.core import security
from app.core.security import hash_api_key
from app.main import create_app

KEY_A='scr_test_key_tenant_a'
KEY_B='scr_test_key_tenant_b'


@pytest.fixture(autouse=True)
def fresh_rate_limiter(monkeypatch):
    monkeypatch.setattr(security,'_buckets',type(security._buckets)(security._buckets.default_factory))


@pytest.fixture
def auth_enabled(monkeypatch):
    cfg=get_settings()
    monkeypatch.setattr(cfg,'api_keys',{hash_api_key(KEY_A):'tenant-a',hash_api_key(KEY_B):'tenant-b'})
    return cfg


def test_auth_disabled_by_default_keeps_header_tenancy():
    with TestClient(create_app()) as client:
        assert client.get('/api/v1/cache/stats',headers={'X-Tenant-ID':'open-tenant'}).status_code==200


def test_missing_or_invalid_key_is_rejected(auth_enabled):
    with TestClient(create_app()) as client:
        missing=client.get('/api/v1/cache/stats')
        assert missing.status_code==401 and missing.headers['www-authenticate']=='Bearer'
        assert client.get('/api/v1/cache/stats',headers={'X-API-Key':'wrong'}).status_code==401
        assert client.get('/api/v1/models').status_code==401
        assert client.get('/api/v1/system/health').status_code==401
        # Liveness stays public for orchestrators and load balancers.
        assert client.get('/health').status_code==200


def test_key_binds_tenant_and_blocks_impersonation(auth_enabled):
    with TestClient(create_app()) as client:
        created=client.post('/api/v1/conversations',headers={'Authorization':f'Bearer {KEY_A}'},json={'title':'Private'})
        assert created.status_code==201
        cid=created.json()['id']
        assert client.get(f'/api/v1/conversations/{cid}',headers={'X-API-Key':KEY_A}).status_code==200
        # Tenant B's key cannot read tenant A's data, and cannot claim tenant A via the header.
        assert client.get(f'/api/v1/conversations/{cid}',headers={'X-API-Key':KEY_B}).status_code==404
        spoof=client.get(f'/api/v1/conversations/{cid}',headers={'X-API-Key':KEY_B,'X-Tenant-ID':'tenant-a'})
        assert spoof.status_code==403
        same=client.get('/api/v1/cache/stats',headers={'X-API-Key':KEY_A,'X-Tenant-ID':'tenant-a'})
        assert same.status_code==200


def test_rate_limit_cannot_be_bypassed_by_rotating_tenant_header(monkeypatch):
    monkeypatch.setattr(get_settings(),'rate_limit_per_minute',2)
    with TestClient(create_app()) as client:
        statuses=[client.post('/api/v1/query',headers={'X-Tenant-ID':f'rotating-{i}'},
                              json={'query':f'rate limit probe {i}','use_cache':False}).status_code for i in range(3)]
        assert statuses[:2]==[200,200] and statuses[2]==429
        limited=client.post('/api/v1/query',headers={'X-Tenant-ID':'another'},json={'query':'probe','use_cache':False})
        assert limited.status_code==429 and int(limited.headers['retry-after'])>=1


def test_rate_limiter_sweeps_idle_buckets(monkeypatch):
    security._buckets['ip:stale'].append(0.0)
    security._buckets['ip:empty']
    monkeypatch.setattr(security,'_last_sweep',0.0)
    security._sweep(10_000.0)
    assert 'ip:stale' not in security._buckets and 'ip:empty' not in security._buckets


def test_api_keys_setting_rejects_plaintext_keys():
    with pytest.raises(ValueError):
        Settings(api_keys={'not-a-hash':'tenant-a'})
    with pytest.raises(ValueError):
        Settings(api_keys={hash_api_key('k'):'bad tenant!'})
    upper=hash_api_key('k').upper()
    assert Settings(api_keys={upper:'tenant-a'}).api_keys=={upper.lower():'tenant-a'}
