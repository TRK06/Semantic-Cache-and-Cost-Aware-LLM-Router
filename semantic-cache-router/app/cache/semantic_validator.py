"""Optional second-stage semantic intent check for vector-retrieved cache candidates.

Cross-encoder scores are model-specific similarity signals, not proof that two
questions can safely share an answer. Deploy only after held-out validation.
"""
from __future__ import annotations
import asyncio
from app.config import get_settings

class SemanticValidatorUnavailable(RuntimeError):
    pass

class CrossEncoderSemanticValidator:
    def __init__(self, model_name: str | None = None):
        cfg=get_settings(); self.model_name=model_name or cfg.semantic_validator_model
        self._model=None; self.error=None; self.available=False
        try:
            from sentence_transformers import CrossEncoder
            self._model=CrossEncoder(self.model_name, device='cpu')
            self.available=True
        except Exception as exc:
            self.error=f'{type(exc).__name__}: {exc}'

    def status(self):
        return {'enabled':True,'available':self.available,'model':self.model_name,'error':self.error,
                'failure_policy':'fail_closed_for_semantic_matches'}

    def score_pairs(self, pairs: list[tuple[str,str]]) -> list[float]:
        if not self.available or self._model is None:
            raise SemanticValidatorUnavailable(self.error or 'Cross-encoder model unavailable')
        try:
            values=self._model.predict(pairs,show_progress_bar=False)
            scores=[float(x) for x in values]
            if len(scores)!=len(pairs) or any(not (-1e-6 <= score <= 1.000001) for score in scores):
                raise ValueError('Cross-encoder returned invalid score count or score outside expected [0,1] STS range')
            return [min(1.0,max(0.0,x)) for x in scores]
        except Exception as exc:
            self.error=f'{type(exc).__name__}: {exc}'; self.available=False; self._model=None
            raise SemanticValidatorUnavailable(self.error) from exc

    async def ascore_pairs(self, pairs: list[tuple[str,str]]) -> list[float]:
        return await asyncio.to_thread(self.score_pairs,pairs)
