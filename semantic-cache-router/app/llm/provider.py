import asyncio, httpx, math, re
from urllib.parse import urlparse
from dataclasses import dataclass
from app.config import get_settings
from app.llm.cost_calculator import estimate_tokens
from app.core.exceptions import ProviderConfigurationError, ProviderError

@dataclass
class LLMResult:
    answer: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    actual_cost_usd: float|None=None
    requested_model: str|None=None
    usage_source: str='estimated'
    provider_model: str|None=None

_LOCAL_HOSTS={'localhost','127.0.0.1','::1','0.0.0.0','host.docker.internal','ollama'}

def is_local_api_base(api_base: str) -> bool:
    """Local OpenAI-compatible servers (Ollama, LM Studio, llama.cpp, vLLM) usually need no API key."""
    host=(urlparse(api_base).hostname or '').lower()
    return host in _LOCAL_HOSTS or host.endswith('.localhost')

def provider_key_required(cfg) -> bool:
    return not is_local_api_base(cfg.llm_api_base)

MOCK_SETUP_HINT=("To get real answers, set LLM_PROVIDER=openai in the backend .env and either add LLM_API_KEY "
    "(OpenAI or any OpenAI-compatible service), or point LLM_API_BASE at a local model server such as "
    "Ollama (http://localhost:11434/v1) with SMALL_MODEL/LARGE_MODEL set to installed models, then restart the API.")

def _mock_answer_for(query: str) -> str:
    """Demo-mode reply: say plainly that no model answered, and how to connect one."""
    words=set(re.findall(r"[a-z']+",query.casefold()))
    if words & {'hello','hi','hey','hiya'}:
        opening="Hello! "
    else:
        opening=""
    return (f"{opening}**Demo mode: this is not a real answer.** No AI model is connected, so your question "
            "was not sent to any LLM. The routing, cost and cache details for this message are real; only the "
            f"reply text is a placeholder.\n\n{MOCK_SETUP_HINT}")


class MockProvider:
    async def generate(self, query: str, model: str) -> LLMResult:
        await asyncio.sleep(0.005)
        answer=_mock_answer_for(query)
        return LLMResult(answer,model,estimate_tokens(query,model),estimate_tokens(answer,model),5.0,
                         requested_model=model,usage_source='estimated',provider_model=model)

class OpenAICompatibleProvider:
    @staticmethod
    def _nonnegative_int(value):
        if isinstance(value,bool): return None
        try:
            n=int(value)
            return n if n>=0 and float(value)==n else None
        except (TypeError,ValueError,OverflowError): return None

    @staticmethod
    def _reported_cost(data, usage):
        candidates=[usage.get('cost_usd'),usage.get('actual_cost_usd'),
                    data.get('cost_usd'),data.get('actual_cost_usd')]
        for value in candidates:
            if isinstance(value,bool): continue
            try:
                result=float(value)
                if math.isfinite(result) and result>=0: return result
            except (TypeError,ValueError): pass
        return None

    async def generate(self, query: str, model: str) -> LLMResult:
        cfg=get_settings()
        if not cfg.llm_api_key and provider_key_required(cfg):
            raise ProviderConfigurationError('LLM_API_KEY is not set. Add it to the backend .env (or use a local '
                'OpenAI-compatible server such as Ollama via LLM_API_BASE) and restart the API.')
        import time
        start=time.perf_counter()
        payload={'model':model,'messages':[{'role':'user','content':query}],
                 'max_tokens':cfg.estimated_output_tokens,'temperature':cfg.llm_temperature}
        headers={'Authorization':f'Bearer {cfg.llm_api_key}'} if cfg.llm_api_key else {}
        try:
            async with httpx.AsyncClient(timeout=cfg.request_timeout_seconds) as client:
                response=await client.post(cfg.llm_api_base.rstrip('/')+'/chat/completions',headers=headers,json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(f'The LLM provider did not respond within {cfg.request_timeout_seconds:g}s.') from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f'Could not reach the LLM provider at LLM_API_BASE ({type(exc).__name__}). '
                'Check the URL and that the server is running.') from exc
        status=response.status_code
        if status in (401,403):
            raise ProviderConfigurationError(f'The LLM provider rejected the API key (HTTP {status}). Check LLM_API_KEY.')
        if status==404:
            raise ProviderConfigurationError(f'The LLM provider does not know model {model!r} or the endpoint '
                '(HTTP 404). Check SMALL_MODEL/LARGE_MODEL and LLM_API_BASE.')
        if status==429:
            raise ProviderError('The LLM provider is rate limiting or out of quota (HTTP 429). Try again later or check your plan.')
        if status>=400:
            raise ProviderError(f'The LLM provider returned HTTP {status}.')
        try:
            data=response.json()
            answer=data['choices'][0]['message']['content'] or ''
        except (ValueError,KeyError,IndexError,TypeError) as exc:
            raise ProviderError('The LLM provider returned a response without an answer.') from exc
        usage=data.get('usage') or {}; returned_model=data.get('model') or model
        provided_input=self._nonnegative_int(usage.get('prompt_tokens',usage.get('input_tokens')))
        provided_output=self._nonnegative_int(usage.get('completion_tokens',usage.get('output_tokens')))
        input_tokens=provided_input if provided_input is not None else estimate_tokens(query,returned_model)
        output_tokens=provided_output if provided_output is not None else estimate_tokens(answer,returned_model)
        if provided_input is not None and provided_output is not None: source='provider'
        elif provided_input is None and provided_output is None: source='estimated'
        else: source='mixed'
        return LLMResult(answer=answer,model=returned_model,input_tokens=input_tokens,output_tokens=output_tokens,
                         latency_ms=(time.perf_counter()-start)*1000,actual_cost_usd=self._reported_cost(data,usage),
                         requested_model=model,usage_source=source,provider_model=returned_model)

class Provider:
    def __init__(self):
        # No silent fallback: when a real provider is selected it is used, and configuration problems
        # surface as clear errors instead of placeholder answers that look like a working model.
        self.impl=OpenAICompatibleProvider() if get_settings().llm_provider=='openai' else MockProvider()
    @property
    def name(self) -> str:
        return 'openai' if isinstance(self.impl,OpenAICompatibleProvider) else 'mock'
    @property
    def mode(self) -> str:
        return 'external' if isinstance(self.impl,OpenAICompatibleProvider) else 'mock'
    async def generate(self, query: str, model: str): return await self.impl.generate(query,model)
