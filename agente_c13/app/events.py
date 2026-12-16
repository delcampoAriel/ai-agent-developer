"""Eventos observables que emite código real; no animaciones ficticias."""
from __future__ import annotations
from datetime import datetime, timezone
from langgraph.config import get_stream_writer

def emit(actor: str, kind: str, **details):
    # Nunca enviar api keys, prompts enteros ni razonamientos internos.
    event={'at':datetime.now(timezone.utc).isoformat(), 'actor':actor,
           'kind':kind, 'details':details}
    get_stream_writer()(event)
