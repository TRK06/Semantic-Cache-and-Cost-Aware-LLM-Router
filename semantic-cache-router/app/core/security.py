import time, re
from collections import defaultdict, deque
from fastapi import Request, HTTPException
from app.config import get_settings

_buckets=defaultdict(deque)
async def rate_limit(request: Request):
    key=request.headers.get(get_settings().tenant_header,'default')+':'+(request.client.host if request.client else 'unknown')
    now=time.monotonic(); bucket=_buckets[key]
    while bucket and bucket[0]<now-60: bucket.popleft()
    if len(bucket)>=get_settings().rate_limit_per_minute: raise HTTPException(status_code=429,detail='Rate limit exceeded')
    bucket.append(now)

def tenant_id(request: Request) -> str:
    value=request.headers.get(get_settings().tenant_header,'default').strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}',value): raise HTTPException(status_code=400,detail='Invalid tenant identifier')
    return value
