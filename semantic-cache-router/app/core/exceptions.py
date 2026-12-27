class UpstreamError(RuntimeError): pass
class CacheUnavailable(RuntimeError): pass

class BudgetExceededError(ValueError):
    def __init__(self, budget_type:str, limit_usd:float, minimum_estimated_cost_usd:float):
        self.budget_type=budget_type
        self.limit_usd=float(limit_usd)
        self.minimum_estimated_cost_usd=float(minimum_estimated_cost_usd)
        super().__init__(f'{budget_type} budget ${limit_usd:.8f} is below the cheapest eligible model estimate ${minimum_estimated_cost_usd:.8f}')

class CoalescingTimeoutError(TimeoutError):
    def __init__(self, timeout_seconds: float):
        self.timeout_seconds=float(timeout_seconds)
        super().__init__(f'Waited {timeout_seconds:g}s for an identical in-flight request')


class ProviderError(RuntimeError):
    """The LLM provider could not produce an answer. ``code`` and the message are safe to show users."""
    code='provider_unavailable'

class ProviderConfigurationError(ProviderError):
    """The provider is selected but not usable as configured (missing/rejected key, unknown model)."""
    code='provider_not_configured'
