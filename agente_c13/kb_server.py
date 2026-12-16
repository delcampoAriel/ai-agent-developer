"""Server MCP de soporte: publica la base de conocimiento del agente. Solo lectura; no envía correos.

Desde la carpeta de la notebook:
  python agente_c13/kb_server.py
Atiende en http://127.0.0.1:8000/mcp por defecto.
"""
import os
from typing import Any

from mcp.server import MCPServer

from app import tools
from app.contracts import SearchArgs, SectionArgs

mcp = MCPServer("itba-support", instructions="Corpus de soporte sintético; solo lectura.")


@mcp.tool()
# @mcp.tool() significa “publicá esta función”. El SDK arma el contrato a partir de lo que escribimos
# por eso el nombre, los tipos y la descripción dejan de ser un simple `detalle`, porue es todo lo que ve quien se conecta
def search_policy(query: str, limit: int = 2) -> list[dict]:
    """Busca las secciones de la base de conocimiento que mejor responden a la consulta."""
    return tools.search_policy(SearchArgs(query=query, limit=limit))


@mcp.tool()
def read_section(heading: str) -> dict[str, Any]:
    """Devuelve una sección completa de la base de conocimiento a partir de su título."""
    return tools.read_section(SectionArgs(heading=heading))


@mcp.resource("support://kb")
def support_knowledge_base() -> str:
    """La base de conocimiento completa, para leerla sin hacer una búsqueda."""
    return (tools.DATA / "knowledge_base.md").read_text(encoding="utf-8")


@mcp.prompt()
def draft_support_reply(subject: str, citations: str) -> str:
    """Instrucciones que el host podría presentarle al modelo. No envía el email."""
    return (f"Prepará un borrador para el asunto {subject!r}. "
            f"Usá solamente la evidencia indicada: {citations}. "
            "Si falta evidencia, indicá la incertidumbre y pedí revisión humana. "
            "Nunca afirmes que el email fue enviado.")


if __name__ == "__main__":
    # El estado del agente queda en el host. Solo demo local: en Internet harían falta TLS y autenticación.
    try:
        mcp.run(transport="streamable-http", stateless_http=True, json_response=True,
                host="127.0.0.1", port=int(os.getenv("MCP_PORT", "8000")))
    except KeyboardInterrupt:
        print("Server apagado")
