import os
import pytest
from app.cache.semantic_validator import CrossEncoderSemanticValidator

@pytest.mark.asyncio
@pytest.mark.skipif(os.environ.get('RUN_CROSS_ENCODER_INTEGRATION')!='1',
                    reason='set RUN_CROSS_ENCODER_INTEGRATION=1 to load the real CrossEncoder model')
async def test_real_cross_encoder_wrapper_loads_and_scores_pairs():
    validator=CrossEncoderSemanticValidator('cross-encoder/stsb-roberta-base')
    assert validator.status()['available'], validator.status()
    scores=await validator.ascore_pairs([
        ('How do I reset my account password?','I forgot my password; how can I change it?'),
        ('Move money into the savings account','Move money out of the savings account'),
    ])
    assert len(scores)==2 and all(0.0<=score<=1.0 for score in scores)
