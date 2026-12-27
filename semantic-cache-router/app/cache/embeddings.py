import asyncio, hashlib, math, re
from app.config import get_settings

class EmbeddingUnavailable(RuntimeError):
    """The configured semantic embedding backend could not be loaded or used."""

class HashEmbedding:
    """Deterministic feature hashing for explicitly selected offline/test use only."""
    def __init__(self, dimensions: int): self.dimensions = dimensions
    def encode(self, text: str) -> list[float]:
        words = re.findall(r"[\w']+", text.lower())
        features = words + [f'{a}_{b}' for a,b in zip(words, words[1:])]
        vector = [0.0] * self.dimensions
        for token in features:
            digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
            n = int.from_bytes(digest, 'big'); idx = n % self.dimensions
            vector[idx] += 1.0 if (n >> 8) & 1 else -1.0
        norm = math.sqrt(sum(v*v for v in vector)) or 1.0
        return [v/norm for v in vector]

class EmbeddingService:
    def __init__(self):
        cfg=get_settings(); self._model=None; self._hash=None; self.error=None
        self.provider=cfg.embedding_provider; self.model_name=cfg.embedding_model
        self.dimensions=cfg.embedding_dimensions; self.backend='unavailable'
        if cfg.embedding_provider=='hash':
            self._hash=HashEmbedding(cfg.embedding_dimensions); self.backend='hash'
            return
        if cfg.embedding_provider=='sentence-transformers':
            try:
                from sentence_transformers import SentenceTransformer
                model=SentenceTransformer(cfg.embedding_model)
                dimension_method=getattr(model,'get_embedding_dimension',None) or model.get_sentence_embedding_dimension
                actual=dimension_method()
                if actual is None or int(actual)!=cfg.embedding_dimensions:
                    raise ValueError(f'Configured embedding dimensions {cfg.embedding_dimensions} do not match model dimensions {actual}')
                self._model=model; self.dimensions=int(actual); self.backend='sentence-transformers'
                return
            except Exception as exc:
                # Never silently substitute hash vectors for a semantic model: exact-match caching
                # keeps working while semantic reuse is reported as unavailable.
                self._model=None; self.backend='unavailable'
                self.error=f'sentence_transformers unavailable ({type(exc).__name__}: {exc})'
                return
        self.error=f'Unsupported embedding provider: {cfg.embedding_provider!r}'

    @property
    def available(self): return self.backend in {'sentence-transformers','hash'}

    def status(self):
        return {'backend':self.backend,'provider_configured':self.provider,'model':self.model_name,'dimensions':self.dimensions,'available':self.available,'error':self.error}

    def encode(self, text: str) -> list[float]:
        text=preprocess_embedding_text(text)
        if self._model is not None:
            try: vector=self._model.encode(text,normalize_embeddings=True).tolist()
            except Exception as exc:
                self.error=f'Sentence Transformers inference failed: {type(exc).__name__}'
                self._model=None; self.backend='unavailable'
                raise EmbeddingUnavailable(self.error) from exc
        elif self._hash is not None: vector=self._hash.encode(text)
        else: raise EmbeddingUnavailable(f'Configured embedding backend is unavailable: {self.error or "unknown load error"}')
        if len(vector)!=self.dimensions:
            self.error=f'Embedding dimension mismatch: expected {self.dimensions}, received {len(vector)}'
            self._model=None; self.backend='unavailable'
            raise EmbeddingUnavailable(self.error)
        return [float(value) for value in vector]

    async def aencode(self, text: str) -> list[float]:
        """Keep synchronous embedding/model inference from blocking the event loop."""
        return await asyncio.to_thread(self.encode,text)

def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or len(a) != len(b): return 0.0
    dot = sum(x*y for x,y in zip(a,b)); na=math.sqrt(sum(x*x for x in a)); nb=math.sqrt(sum(y*y for y in b))
    return max(-1.0, min(1.0, dot/(na*nb))) if na and nb else 0.0

def normalize_query(text: str) -> str:
    return ' '.join(text.casefold().split())

def preprocess_embedding_text(text: str) -> str:
    """Canonicalize whitespace only; retain negation, order, punctuation and casing."""
    return ' '.join(text.split())
