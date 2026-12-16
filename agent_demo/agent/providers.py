"""Capa 1 — Acceso al modelo (C1, C3, C4) + Function Calling (C9).

El resto del agente solo conoce `ModelProvider.decide()`. Cambiar Gemini por Ollama,
OpenAI o un fake no toca el loop ni las Tools.

Formato de `messages` (independiente del proveedor):
    {"role": "user", "text": "..."}
    {"role": "assistant", "tool_name": "...", "arguments": {...}, "raw": <nativo>}
    {"role": "tool", "tool_name": "...", "result": {...}}   # la Observation
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from .tools import ToolSpec


@dataclass
class Decision:
    """Propuesta del modelo para este paso: respuesta final o una Tool Call."""
    final_answer: str | None = None
    tool_name: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    raw: Any = None  # contenido nativo del proveedor que hay que devolverle tal cual

    @property
    def is_final(self) -> bool:
        return self.tool_name is None


class ModelProvider(Protocol):
    def decide(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> Decision: ...


class FakeProvider:
    """Provider guionado para tests y para correr la demo sin API key ni red."""

    def __init__(self, script: list[Decision]):
        self._script = list(script)
        self.calls: list[dict] = []  # qué vio el "modelo" en cada paso, para inspeccionar en tests

    def decide(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> Decision:
        self.calls.append({"messages": list(messages), "tools": [t.name for t in tools]})
        if not self._script:
            return Decision(final_answer="(fake) No hay más pasos guionados.")
        return self._script.pop(0)


class GeminiProvider:
    """Function Calling nativo de Gemini. Declaramos Tools; la ejecución queda en nuestro runtime."""

    def __init__(self, api_key: str, model: str, temperature: float = 0.2,
                 max_retries: int = 2, backoff_s: float = 1.0):
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._temperature = temperature
        self._max_retries = max_retries
        self._backoff_s = backoff_s

    def decide(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> Decision:
        from google.genai import types

        declarations = [
            types.FunctionDeclaration(
                name=spec.name,
                description=spec.description,
                parameters_json_schema=spec.args_model.model_json_schema(),
            )
            for spec in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=self._temperature,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
        )
        response = self._generate_with_retry(self._to_contents(messages), config)

        parts = response.candidates[0].content.parts if response.candidates else None
        call_part = next((p for p in parts or [] if p.function_call), None)
        if call_part is not None:
            # El loop ejecuta una Tool por paso. Devolvemos solo esa parte (con su
            # thought_signature, que Gemini 3 exige recibir de vuelta en el próximo turno).
            return Decision(
                tool_name=call_part.function_call.name,
                arguments=dict(call_part.function_call.args or {}),
                raw=types.Content(role="model", parts=[call_part]),
            )
        return Decision(final_answer=response.text or "")

    def _generate_with_retry(self, contents: list, config: Any):
        """Resiliencia de C3: reintenta solo fallas transitorias (5xx, 429) con backoff exponencial."""
        from google.genai import errors

        for attempt in range(self._max_retries + 1):
            try:
                return self._client.models.generate_content(model=self._model, contents=contents, config=config)
            except errors.APIError as exc:
                transient = isinstance(exc, errors.ServerError) or exc.code == 429
                if not transient or attempt == self._max_retries:
                    raise
                time.sleep(self._backoff_s * 2**attempt)

    @staticmethod
    def _to_contents(messages: list[dict]) -> list:
        from google.genai import types

        contents = []
        for msg in messages:
            if msg["role"] == "user":
                contents.append(types.Content(role="user", parts=[types.Part.from_text(text=msg["text"])]))
            elif msg["role"] == "assistant":
                contents.append(msg.get("raw") or types.Content(
                    role="model",
                    parts=[types.Part.from_function_call(name=msg["tool_name"], args=msg["arguments"])],
                ))
            elif msg["role"] == "tool":
                contents.append(types.Content(role="user", parts=[
                    types.Part.from_function_response(name=msg["tool_name"], response=msg["result"]),
                ]))
        return contents
