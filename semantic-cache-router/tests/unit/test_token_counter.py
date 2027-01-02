"""Token estimation never returns zero and reports which method it used."""
from app.llm.token_counter import TokenCounter, estimate_tokens


def test_empty_text_still_counts_one_token():
    assert estimate_tokens('')==1


def test_estimate_grows_with_text_length():
    assert estimate_tokens('word '*400)>estimate_tokens('word')


def test_counter_records_method():
    counter=TokenCounter()
    counter.estimate('hello world')
    assert counter.last_method in {'tiktoken','character_approximation'}


def test_character_fallback_is_about_four_characters_per_token(monkeypatch):
    import builtins
    real_import=builtins.__import__
    def no_tiktoken(name,*args,**kwargs):
        if name=='tiktoken':
            raise ImportError
        return real_import(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',no_tiktoken)
    counter=TokenCounter()
    assert counter.estimate('x'*40)==10 and counter.last_method=='character_approximation'
