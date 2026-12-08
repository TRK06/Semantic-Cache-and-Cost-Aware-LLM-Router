import builtins, sys, types
import pytest
from types import SimpleNamespace
from app.cache.embeddings import EmbeddingService, EmbeddingUnavailable


def cfg(provider='hash',dimensions=16):
 return SimpleNamespace(embedding_provider=provider,embedding_model='sentence-transformers/all-MiniLM-L6-v2',embedding_dimensions=dimensions)

def test_hash_backend_is_available_only_when_explicitly_selected(monkeypatch):
 monkeypatch.setattr('app.cache.embeddings.get_settings',lambda:cfg('hash',16))
 service=EmbeddingService()
 assert service.backend=='hash' and service.available and len(service.encode('test'))==16

def test_missing_sentence_transformers_is_not_silently_claimed_as_semantic(monkeypatch):
 monkeypatch.setattr('app.cache.embeddings.get_settings',lambda:cfg('sentence-transformers',384))
 original=builtins.__import__
 def no_transformers(name,*args,**kwargs):
  if name=='sentence_transformers': raise ModuleNotFoundError('test dependency deliberately absent')
  return original(name,*args,**kwargs)
 monkeypatch.setattr(builtins,'__import__',no_transformers)
 service=EmbeddingService()
 assert service.backend=='unavailable' and not service.available and service.error
 with pytest.raises(EmbeddingUnavailable): service.encode('hello')

def test_embedding_dimension_must_match_configured_index_dimension(monkeypatch):
 monkeypatch.setattr('app.cache.embeddings.get_settings',lambda:cfg('sentence-transformers',384))
 class FakeModel:
  def __init__(self,*args,**kwargs): pass
  def get_sentence_embedding_dimension(self): return 768
 module=types.ModuleType('sentence_transformers'); module.SentenceTransformer=FakeModel
 monkeypatch.setitem(sys.modules,'sentence_transformers',module)
 service=EmbeddingService()
 assert service.backend=='unavailable' and 'do not match' in service.error

def test_sentence_transformer_inference_failure_marks_backend_unavailable(monkeypatch):
 monkeypatch.setattr('app.cache.embeddings.get_settings',lambda:cfg('sentence-transformers',384))
 class BrokenModel:
  def __init__(self,*args,**kwargs): pass
  def get_sentence_embedding_dimension(self): return 384
  def encode(self,*args,**kwargs): raise OSError('device failure')
 module=types.ModuleType('sentence_transformers'); module.SentenceTransformer=BrokenModel
 monkeypatch.setitem(sys.modules,'sentence_transformers',module)
 service=EmbeddingService()
 with pytest.raises(EmbeddingUnavailable): service.encode('runtime failure')
 assert service.backend=='unavailable' and not service.available and 'inference failed' in service.error
