"""Token counting with an optional model-aware tokenizer and an explicit estimate fallback."""
class TokenCounter:
    def __init__(self): self.last_method='character_approximation'
    def estimate(self, text:str, model:str|None=None) -> int:
        try:
            import tiktoken
            encoding=tiktoken.encoding_for_model(model or 'gpt-4o-mini')
            self.last_method='tiktoken'
            return max(1,len(encoding.encode(text)))
        except Exception:
            self.last_method='character_approximation'
            return max(1,(len(text)+3)//4)

def estimate_tokens(text:str, model:str|None=None) -> int:
    return TokenCounter().estimate(text,model)
