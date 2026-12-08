from dataclasses import dataclass
import re
from app.config import get_settings
from app.llm.token_counter import estimate_tokens as _estimate_tokens

class UnknownModelPriceError(ValueError):
    """No configured price is available for the reported/requested model."""

@dataclass(frozen=True)
class ModelPrice:
    input_per_million: float
    output_per_million: float
    version: str

@dataclass(frozen=True)
class PriceResolution:
    price: ModelPrice
    configured_model: str
    pricing_rule: str

_DATE_OR_VERSION_SUFFIX = re.compile(r"(?:20\d{2}-\d{2}-\d{2}(?:-[a-z0-9.]+)?|20\d{2}-\d{2}|v\d+(?:\.\d+)*)\Z", re.I)

class CostCalculator:
    def __init__(self):
        s=get_settings()
        self.prices={
            s.small_model:ModelPrice(s.small_input_price_per_million,s.small_output_price_per_million,s.pricing_version),
            s.large_model:ModelPrice(s.large_input_price_per_million,s.large_output_price_per_million,s.pricing_version),
        }
        self.aliases=dict(getattr(s,'model_price_aliases',{}) or {})

    def resolve(self, model: str, requested_model: str | None = None,
                conservative_unknown: bool = False) -> PriceResolution:
        """Resolve a provider ID to configured pricing and report the applied rule.

        Unknown provider IDs remain errors unless the caller explicitly requests
        the documented conservative post-call fallback. That fallback uses the
        highest configured input and output rates (independently) and is never
        presented as provider invoice cost.
        """
        if model in self.prices:
            return PriceResolution(self.prices[model],model,'configured_exact_model')
        alias_target=self.aliases.get(model)
        if alias_target is not None:
            if alias_target not in self.prices:
                if not conservative_unknown:
                    raise UnknownModelPriceError(
                        f"Pricing alias {model!r} targets unconfigured model {alias_target!r}"
                    )
            else:
                return PriceResolution(self.prices[alias_target],alias_target,'configured_provider_alias')
        for configured,price in self.prices.items():
            if model and model.startswith(configured+'-'):
                suffix=model[len(configured)+1:]
                if _DATE_OR_VERSION_SUFFIX.fullmatch(suffix):
                    return PriceResolution(price,configured,'configured_model_date_or_version_suffix')
        if conservative_unknown:
            max_input=max(price.input_per_million for price in self.prices.values())
            max_output=max(price.output_per_million for price in self.prices.values())
            versions=sorted({price.version for price in self.prices.values()})
            version='conservative-max:'+','.join(versions)
            return PriceResolution(ModelPrice(max_input,max_output,version),
                                   requested_model or 'unknown_provider_model',
                                   'conservative_max_configured_rates_unknown_provider_model')
        raise UnknownModelPriceError(
            f"No configured price for model {model!r}; configure an alias or add its price before accounting"
        )

    def resolve_price(self, model: str, requested_model: str | None = None) -> tuple[ModelPrice, str]:
        """Compatibility helper returning the price and canonical configured ID."""
        result=self.resolve(model,requested_model)
        return result.price,result.configured_model

    def estimate_with_provenance(self, model: str, input_tokens: int, output_tokens: int,
                                 requested_model: str | None = None,
                                 conservative_unknown: bool = False) -> dict:
        if input_tokens < 0 or output_tokens < 0:
            raise ValueError('Token counts cannot be negative')
        resolved=self.resolve(model,requested_model,conservative_unknown)
        estimate=(input_tokens*resolved.price.input_per_million+
                  output_tokens*resolved.price.output_per_million)/1_000_000
        return {
            'estimated_cost_usd':estimate,
            'pricing_version':resolved.price.version,
            'pricing_rule':resolved.pricing_rule,
            'configured_model':resolved.configured_model,
        }

    def estimate(self, model: str, input_tokens: int, output_tokens: int,
                 requested_model: str | None = None) -> float:
        return self.estimate_with_provenance(model,input_tokens,output_tokens,requested_model)['estimated_cost_usd']

    def pricing_version(self, model: str, requested_model: str | None = None) -> str:
        return self.resolve(model,requested_model).price.version

    def baseline_large(self, input_tokens: int, output_tokens: int) -> float:
        s=get_settings()
        return self.estimate(s.large_model,input_tokens,output_tokens)

    def conservative_estimate(self, input_tokens: int, output_tokens: int) -> float:
        """Worst configured model price, used to hold capacity before provider identity is known."""
        if input_tokens < 0 or output_tokens < 0:
            raise ValueError('Token counts cannot be negative')
        max_input=max(price.input_per_million for price in self.prices.values())
        max_output=max(price.output_per_million for price in self.prices.values())
        return (input_tokens*max_input+output_tokens*max_output)/1_000_000


def estimate_tokens(text: str, model: str | None = None) -> int:
    return _estimate_tokens(text,model)
