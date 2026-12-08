import pytest
from app.cache.semantic_cache import SemanticCache
from scripts.evaluate_semantic_matching import load_split, metric_row, select_threshold, DEFAULT_CAL, DEFAULT_EVAL, ensure_disjoint_splits
from app.cache.intent_safety import detect_intent_conflict

def enable_semantic(monkeypatch):
    import app.cache.semantic_cache as semantic_module
    cfg=semantic_module.get_settings().model_copy(update={'semantic_cache_experimental_enabled':True})
    monkeypatch.setattr(semantic_module,'get_settings',lambda:cfg)
    return cfg

class ConstantEmbeddings:
    available=True
    backend='test'
    error=None
    async def aencode(self,text): return [1.0,0.0]

class RejectValidator:
    def __init__(self,score=0.1,raises=False): self.score=score; self.raises=raises; self.calls=0
    def status(self): return {'enabled':True,'available':True}
    async def ascore_pairs(self,pairs):
        self.calls+=1
        if self.raises: raise RuntimeError('validator unavailable')
        return [self.score for _ in pairs]

@pytest.mark.asyncio
async def test_validator_rejection_never_reuses_semantic_candidate_but_exact_match_remains(monkeypatch):
    enable_semantic(monkeypatch)
    validator=RejectValidator(score=0.1); cache=SemanticCache(embeddings=ConstantEmbeddings(),semantic_validator=validator)
    await cache.store('Turn on account notifications','Notifications are enabled in Settings.','gpt-4o-mini','validator-test')
    assert await cache.lookup('Enable alerts for my account','validator-test',threshold=.9) is None
    assert validator.calls==1
    stats=await cache.stats('validator-test')
    assert stats['validator_rejected']==1 and stats['validator_errors']==0
    exact=await cache.lookup('Turn on account notifications','validator-test')
    assert exact and exact['cache_type']=='exact'
    assert validator.calls==1

@pytest.mark.asyncio
async def test_validator_error_fails_closed_for_semantic_reuse(monkeypatch):
    enable_semantic(monkeypatch)
    cache=SemanticCache(embeddings=ConstantEmbeddings(),semantic_validator=RejectValidator(raises=True))
    await cache.store('Enable backup synchronization','Backup sync can be enabled in Preferences.','gpt-4o-mini','validator-down')
    assert await cache.lookup('Turn on backup sync','validator-down',threshold=.9) is None
    stats=await cache.stats('validator-down')
    assert stats['validator_errors']==1 and stats['validator_rejected']==1

@pytest.mark.asyncio
async def test_validator_approval_attaches_validation_score(monkeypatch):
    enable_semantic(monkeypatch)
    validator=RejectValidator(score=.93); cache=SemanticCache(embeddings=ConstantEmbeddings(),semantic_validator=validator)
    await cache.store('Where can I configure notification alerts?','Open notification preferences.','gpt-4o-mini','validator-allow')
    hit=await cache.lookup('How do I set alert preferences?','validator-allow',threshold=.9)
    assert hit and hit['cache_type']=='semantic' and hit['validation_score']==pytest.approx(.93)

@pytest.mark.asyncio
@pytest.mark.parametrize('query,candidate',[
    ('Enable account notifications','Disable account notifications'),
    ('Increase the font size','Decrease the font size'),
    ('Deposit money into my bank account','Withdraw money from my bank account'),
    ('Put 125 dollars into the shared travel fund','Take 125 dollars out of the shared travel fund'),
    ('Move funds into my rainy-day savings from checking','Move funds out of my rainy-day savings to checking'),
    ('Copy files from the phone to the tablet','Copy files from the tablet to the phone'),
])
async def test_explicit_opposite_intents_are_blocked_even_if_models_would_approve(query,candidate,monkeypatch):
    enable_semantic(monkeypatch)
    validator=RejectValidator(score=.99); cache=SemanticCache(embeddings=ConstantEmbeddings(),semantic_validator=validator)
    await cache.store(candidate,'unsafe cached response','gpt-4o-mini','intent-guard')
    assert detect_intent_conflict(query,candidate)
    assert await cache.lookup(query,'intent-guard',threshold=.9) is None
    # The deterministic conflict guard rejects before asking the model validator.
    assert validator.calls==0


@pytest.mark.asyncio
async def test_intent_guard_rejections_are_counted_without_raising_cache_hits(monkeypatch):
    enable_semantic(monkeypatch)
    cache=SemanticCache(embeddings=ConstantEmbeddings(),semantic_validator=RejectValidator(score=.99))
    await cache.store('Disable mobile notifications','Notifications can be disabled in Settings.','gpt-4o-mini','intent-metric')
    assert await cache.lookup('Enable mobile notifications','intent-metric',threshold=.9) is None
    stats=await cache.stats('intent-metric')
    assert stats['intent_rejected']==1 and stats['semantic_hits']==0


def test_final_evaluation_split_is_disjoint_and_contains_required_opposites():
    from pathlib import Path
    calibration,cal_texts=load_split(DEFAULT_CAL,'calibration')
    evaluation,eval_texts=load_split(DEFAULT_EVAL,'final_evaluation')
    from scripts.evaluate_semantic_matching import DEFAULT_EXTRA_EVAL
    additional,additional_texts=load_split(DEFAULT_EXTRA_EVAL,'final_evaluation')
    development_splits=[]
    for development_path in DEFAULT_EVAL.parent.glob('semantic_match_development*.json'):
        _,dev_texts=load_split(development_path,'development')
        development_splits.append((development_path.name,dev_texts))
    ensure_disjoint_splits([('calibration',cal_texts),('final-evaluation-v2',eval_texts),
                            ('additional-final-v1',additional_texts),*development_splits])
    assert len(calibration['pairs'])==40
    assert len(evaluation['pairs'])==48
    assert len(additional['pairs'])==48
    assert sum(p['label']==1 for p in additional['pairs'])==24
    assert sum(p['label']==0 for p in additional['pairs'])==24
    categories={p['category'] for p in evaluation['pairs'] if p['label']==0}
    for expected in ('opposite_intent_enable_disable','opposite_intent_increase_decrease',
                     'opposite_intent_deposit_withdraw','opposite_intent_source_destination'):
        assert expected in categories
    additional_categories={p['category'] for p in additional['pairs'] if p['label']==0}
    assert {'cost_provenance_estimated_actual_reversal','tenant_scope_substitution','failure_policy_open_closed'} <= additional_categories
    from app.cache.intent_safety import detect_intent_conflict
    assert not [p['id'] for p in evaluation['pairs'] if p['label']==1 and detect_intent_conflict(p['query_a'],p['query_b'])]
    assert not [p['id'] for p in evaluation['pairs'] if p['label']==0 and p['category'].startswith('opposite_intent')
                and not detect_intent_conflict(p['query_a'],p['query_b'])]


def test_calibration_threshold_selection_uses_minimum_precision_constraint():
    pairs=[{'label':1},{'label':1},{'label':0},{'label':0}]
    selection=select_threshold(pairs,[.98,.91,.95,.20],.9)
    assert selection['threshold']==.98
    assert selection['calibration_metrics']['precision']==1.0
    assert selection['calibration_metrics']['cache_hit_coverage']==.25
    metrics=metric_row(pairs,[True,False,True,False])
    assert metrics['precision']==.5 and metrics['recall']==.5 and metrics['false_positive_rate']==.5
    assert metrics['confidence_intervals_95']['precision'][0] < .5 < metrics['confidence_intervals_95']['precision'][1]
    assert metrics['confidence_intervals_95']['cache_hit_coverage'][0] < .5 < metrics['confidence_intervals_95']['cache_hit_coverage'][1]
