"""Cached, non-secret provider connectivity checks.

A provider is only labelled connected after a real operation: the mock adapter
is intrinsically local, while the OpenAI-compatible adapter must answer an
authenticated GET /models request. Configuration alone never implies connected.
"""
from __future__ import annotations
import time
import httpx
from app.config import get_settings
from app.llm.provider import provider_key_required

class ProviderHealth:
    _cache: dict[str, tuple[float, dict]] = {}

    def __init__(self, ttl_seconds: float = 30.0):
        self.ttl=ttl_seconds

    async def check(self, force: bool = False) -> dict:
        cfg=get_settings()
        key=cfg.llm_provider
        now=time.monotonic()
        cached=self._cache.get(key)
        if not force and cached and now-cached[0] < self.ttl:
            return cached[1]
        result=await self._probe()
        self._cache[key]=(time.monotonic(),result)
        return result

    async def _probe(self) -> dict:
        cfg=get_settings()
        checked_at=time.time()
        if cfg.llm_provider != 'openai':
            return {'provider':'mock','provider_class':'MockProvider','mode':'mock',
                    'status':'connected','label':'Connected',
                    'detail':'Mock provider: responses are generated locally; no external LLM call or external cost.',
                    'authenticated_request':False,'checked_at':checked_at}
        base={'provider':'openai','provider_class':'OpenAICompatibleProvider','mode':'external','checked_at':checked_at}
        if not cfg.llm_api_key and provider_key_required(cfg):
            return {**base,'status':'configuration_required','label':'Configuration required',
                    'detail':'LLM_API_KEY is not configured. Add it to the backend environment (keys are never '
                             'returned to the browser), or use a local OpenAI-compatible server via LLM_API_BASE.',
                    'authenticated_request':False}
        headers={'Authorization':f'Bearer {cfg.llm_api_key}'} if cfg.llm_api_key else {}
        try:
            timeout=min(5.0,float(cfg.request_timeout_seconds))
            async with httpx.AsyncClient(timeout=timeout) as client:
                response=await client.get(cfg.llm_api_base.rstrip('/')+'/models',headers=headers)
        except Exception as exc:
            return {**base,'status':'unavailable','label':'Unreachable',
                    'detail':f'Could not reach LLM_API_BASE ({type(exc).__name__}). Check the URL and that the server is running.',
                    'authenticated_request':False}
        if 200 <= response.status_code < 300:
            return {**base,'status':'connected','label':'Connected',
                    'detail':'GET /models succeeded. No generation was performed.','authenticated_request':bool(headers)}
        if response.status_code in (401,403):
            return {**base,'status':'configuration_required','label':'API key rejected',
                    'detail':f'The provider rejected LLM_API_KEY (HTTP {response.status_code}). Answers will fail until it is fixed.',
                    'authenticated_request':True}
        return {**base,'status':'unavailable','label':'Unavailable',
                'detail':f'Provider connectivity test returned HTTP {response.status_code}.','authenticated_request':bool(headers)}
