"""Per-request token channel used to stream answers without threading callbacks through every layer.

A streaming endpoint installs a sink with ``token_sink``; the provider emits ``token`` events as text
arrives, the query service emits ``model`` before each generation attempt and ``reset`` before a
fallback attempt (so the client discards partial text). Without a sink these calls are no-ops and
the normal, non-streaming request path is unchanged.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable

_sink: ContextVar[Callable[[dict],None] | None]=ContextVar('token_sink',default=None)


def streaming_enabled() -> bool:
    return _sink.get() is not None


def emit(event: dict) -> None:
    sink=_sink.get()
    if sink is not None: sink(event)


@contextmanager
def token_sink(callback: Callable[[dict],None]):
    token=_sink.set(callback)
    try: yield
    finally: _sink.reset(token)
