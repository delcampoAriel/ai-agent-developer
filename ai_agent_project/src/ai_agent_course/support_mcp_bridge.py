"""Búsqueda local de soporte (C13) con el contrato que consumen las Clases 14 y 15.

Misma lógica lexical que ``search_policy`` de ``agente_c13/app/tools.py``, pero
leyendo la base de ``ai_agent_project/data/mock_gmail``. Es solo lectura y no
usa transporte MCP: es la función que un server MCP podría publicar.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

KB_FILENAME = "knowledge_base.md"
STOPWORDS = {
    "para", "como", "esto", "esta", "este", "unos", "unas", "sobre",
    "quiero", "necesito", "cliente", "consulta",
}


class SupportHit(BaseModel):
    """Sección recuperada; ``source`` + ``locator`` forman la cita."""

    source: str
    locator: str
    content: str
    score: int = Field(ge=0)


class KBSearch(BaseModel):
    """Resultado de la búsqueda; ``partial`` indica que no hubo evidencia."""

    status: Literal["success", "partial"]
    hits: list[SupportHit] = Field(default_factory=list)


def _norm(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in plain if not unicodedata.combining(c))


def search_support_kb(
    project_dir: str | Path, query: str, top_k: int = 2
) -> KBSearch:
    """Devuelve hasta ``top_k`` secciones relevantes; sin evidencia, ``hits`` vacío."""
    if top_k < 1:
        raise ValueError("top_k debe ser mayor o igual a 1")

    kb_path = Path(project_dir) / "data" / "mock_gmail" / KB_FILENAME
    doc = kb_path.read_text(encoding="utf-8")
    sections = re.findall(r"^## (.+?)\n([\s\S]*?)(?=^## |\Z)", doc, re.M)
    terms = set(re.findall(r"[a-z0-9]{4,}", _norm(query))) - STOPWORDS

    ranked = []
    for heading, body in sections:
        title, text = _norm(heading), _norm(body)
        # Una coincidencia en el título vale 3; en el cuerpo, 1.
        score = sum(3 for t in terms if t in title) + sum(1 for t in terms if t in text)
        ranked.append(SupportHit(source=KB_FILENAME, locator=heading.strip(),
                                 content=body.strip(), score=score))
    ranked.sort(key=lambda hit: hit.score, reverse=True)

    best = ranked[0].score if ranked else 0
    threshold = max(2, round(best * 0.35))
    hits = [h for h in ranked if h.score >= threshold][:top_k]
    return KBSearch(status="success" if hits else "partial", hits=hits)
