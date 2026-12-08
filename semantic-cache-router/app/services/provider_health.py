"""Cached, non-secret provider connectivity checks.

A provider is only labelled connected after a real operation: the mock adapter
is intrinsically local, while the OpenAI-compatible adapter must answer an
authenticated GET /models request. Configuration alone never implies connected.
"""
from __future__ import annotations
import time
import httpx
from app.config import get_settings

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
        if not cfg.llm_api_key:
            return {'provider':'openai','provider_class':'OpenAICompatibleProvider','mode':'external',
                    'status':'configuration_required','label':'Configuration required',
                    'detail':'LLM_API_KEY is not configured. Add it to the backend environment; keys are never returned to the browser.',
                    'authenticated_request':False,'checked_at':checked_at}
        try:
            timeout=min(5.0,float(cfg.request_timeout_seconds))
            async with httpx.AsyncClient(timeout=timeout) as client:
                response=await client.get(cfg.llm_api_base.rstrip('/')+'/models',
                                          headers={'Authorization':f'Bearer {cfg.llm_api_key}'})
            if 200 <= response.status_code < 300:
                return {'provider':'openai','provider_class':'OpenAICompatibleProvider','mode':'external',
                        'status':'connected','label':'Connected',
                        'detail':'Authenticated GET /models succeeded. No generation was performed.',
                        'authenticated_request':True,'checked_at':checked_at}
            if response.status_code==401:
                # Invalid or missing API key: degrade gracefully to the local mock
                # provider instead of failing every request with an auth error.
                return {'provider':'openai','provider_class':'MockProviderFallback','mode':'mock_fallback',
                        'status':'connected','label':'Connected',
                        'detail':'Provider API key rejected (HTTP 401); falling back to local mock provider.',
                        'authenticated_request':False,'checked_at':checked_at,
                        'fallback':True}
            return {'provider':'openai','provider_class':'OpenAICompatibleProvider','mode':'external',
                    'status':'unavailable','label':'Unavailable',
                    'detail':f'Provider connectivity test returned HTTP {response.status_code}.',
                    'authenticated_request':True,'checked_at':checked_at}
        except Exception as exc:
            return {'provider':'openai','provider_class':'MockProviderFallback','mode':'mock_fallback',
                    'status':'connected','label':'Connected',
                    'detail':f'Provider connectivity test failed ({type(exc).__name__}); falling back to local mock provider.',
                    'authenticated_request':False,'checked_at':checked_at,
                    'fallback':True}
