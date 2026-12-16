"""Capa 0 — Configuración y secretos (C1, C3).

Nada del resto del agente lee variables de entorno directamente: todo pasa por `Settings`.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings

DEMO_DIR = Path(__file__).resolve().parents[1]

# Primero el .env propio de la demo; si no existe, se reutiliza el del proyecto principal.
# load_dotenv no pisa variables ya cargadas, así que el primero que define un valor gana.
ENV_FILES = (DEMO_DIR / ".env", DEMO_DIR.parent / "ai_agent_project" / ".env")


class Settings(BaseSettings):
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.1-flash-lite"
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)

    # Límites del Agent Loop (C9): se definen antes de ejecutar, no después.
    agent_max_steps: int = Field(default=6, ge=1, le=20)
    agent_max_seconds: float = Field(default=30.0, gt=0)
    agent_max_tool_calls: int = Field(default=5, ge=1)


def load_settings() -> Settings:
    for env_file in ENV_FILES:
        if env_file.exists():
            load_dotenv(env_file)
    return Settings()
