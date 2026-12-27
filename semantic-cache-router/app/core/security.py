"""Request identity (optional API-key authentication), tenant resolution and rate limiting.

Authentication is disabled when ``API_KEYS`` is empty, which keeps local development and the
offline test-suite friction-free. When enabled, every ``/api/v1`` route requires a key sent as
``Authorization: Bearer <key>`` or ``X-API-Key: <key>``. Keys are configured only as SHA-256
hashes mapped to a tenant, so plaintext keys never live in configuration, and the tenant is derived
from the key instead of trusting a client-supplied header.
"""
import hashlib, hmac, re, time
from collections import defaultdict, deque
from fastapi import Request, HTTPException
from app.config import get_settings

_TENANT_PATTERN=re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}')
_MAX_BUCKETS=10_000
_buckets: dict[str,deque]=defaultdict(deque)
_last_sweep=0.0


def hash_api_key(key: str) -> str:
    """Return the SHA-256 hex digest stored in ``API_KEYS`` for a plaintext key."""
    return hashlib.sha256(key.encode('utf-8')).hexdigest()


def auth_enabled() -> bool:
    return bool(get_settings().api_keys)


def _presented_key(request: Request) -> str | None:
    header=request.headers.get('authorization','')
    scheme,_,credentials=header.partition(' ')
    if scheme.lower()=='bearer' and credentials.strip(): return credentials.strip()
    key=request.headers.get('x-api-key','').strip()
    return key or None


def _tenant_for_key(key: str) -> str | None:
    digest=hash_api_key(key)
    match=None
    # Compare against every configured hash in constant time; do not short-circuit.
    for stored,tenant in get_settings().api_keys.items():
        if hmac.compare_digest(digest,stored): match=tenant
    return match


def authenticated_tenant(request: Request) -> str | None:
    """Resolve and cache the tenant bound to the presented API key; ``None`` when auth is disabled."""
    if not auth_enabled(): return None
    cached=getattr(request.state,'authenticated_tenant',None)
    if cached: return cached
    key=_presented_key(request)
    if not key:
        raise HTTPException(status_code=401,detail='API key required',headers={'WWW-Authenticate':'Bearer'})
    tenant=_tenant_for_key(key)
    if tenant is None:
        raise HTTPException(status_code=401,detail='Invalid API key',headers={'WWW-Authenticate':'Bearer'})
    request.state.authenticated_tenant=tenant
    return tenant


async def require_api_key(request: Request) -> None:
    """Router-level dependency: enforce authentication on every protected route."""
    authenticated_tenant(request)


def tenant_id(request: Request) -> str:
    header=request.headers.get(get_settings().tenant_header)
    bound=authenticated_tenant(request)
    if bound is not None:
        if header is not None and header.strip()!=bound:
            raise HTTPException(status_code=403,detail='API key is not authorised for the requested tenant')
        return bound
    value=(header or 'default').strip()
    if not _TENANT_PATTERN.fullmatch(value): raise HTTPException(status_code=400,detail='Invalid tenant identifier')
    return value


def _rate_limit_key(request: Request) -> str:
    # Never key on the unauthenticated tenant header: rotating it would bypass the limit.
    tenant=authenticated_tenant(request)
    if tenant is not None: return 'tenant:'+tenant
    return 'ip:'+(request.client.host if request.client else 'unknown')


def _sweep(now: float) -> None:
    """Drop idle buckets so the limiter's memory stays bounded."""
    global _last_sweep
    # Sweep once a minute, or once a second while over the cap, so a full table cannot make
    # every request scan all buckets.
    if now-_last_sweep<(1 if len(_buckets)>=_MAX_BUCKETS else 60): return
    _last_sweep=now
    for key in [k for k,b in _buckets.items() if not b or b[-1]<now-60]: _buckets.pop(key,None)


async def rate_limit(request: Request):
    limit=get_settings().rate_limit_per_minute
    now=time.monotonic(); _sweep(now)
    bucket=_buckets[_rate_limit_key(request)]
    while bucket and bucket[0]<now-60: bucket.popleft()
    if len(bucket)>=limit:
        retry_after=max(1,int(60-(now-bucket[0]))+1)
        raise HTTPException(status_code=429,detail='Rate limit exceeded',headers={'Retry-After':str(retry_after)})
    bucket.append(now)
