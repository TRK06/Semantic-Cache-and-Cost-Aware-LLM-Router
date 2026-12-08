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
