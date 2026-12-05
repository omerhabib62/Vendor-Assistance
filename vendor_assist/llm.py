"""LLM client interface and implementations.

The rest of the code depends only on :class:`LLMClient`, so both Step 1 and
Step 2 can be tested offline with :class:`FakeClient`.
"""

from __future__ import annotations

import os
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


@runtime_checkable
class LLMClient(Protocol):
    """Minimal interface for a structured-output LLM call."""

    def extract(
        self,
        system_prompt: str,
        user_text: str,
        response_schema: type[BaseModel],
    ) -> BaseModel:
        """Return an instance of ``response_schema`` for the given text."""
        ...


class FakeClient:
    """Deterministic offline client.

    ``responses`` is consumed in order.  Each item may be:
    * an instance of the requested schema,
    * any :class:`BaseModel` (validated into the requested schema),
    * a mapping (validated into the requested schema),
    * a callable receiving ``(system_prompt, user_text, response_schema)``,
    * an exception instance, which is raised (useful for failure-path tests).
    """

    def __init__(self, responses: list[Any] | Any | None = None) -> None:
        if responses is None:
            self._responses: list[Any] = []
        elif isinstance(responses, (list, tuple)):
            self._responses = list(responses)
        else:
            self._responses = [responses]
        self.calls: list[dict[str, Any]] = []

    def extract(
        self,
        system_prompt: str,
        user_text: str,
        response_schema: type[BaseModel],
    ) -> BaseModel:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_text": user_text,
                "response_schema": response_schema,
            }
        )
        if not self._responses:
            raise RuntimeError("FakeClient has no queued responses left")
        item = self._responses.pop(0)

        if isinstance(item, BaseException):
            raise item
        if callable(item):
            item = item(system_prompt, user_text, response_schema)
        if isinstance(item, response_schema):
            return item
        if isinstance(item, BaseModel):
            return response_schema.model_validate(item.model_dump())
        return response_schema.model_validate(item)


class GeminiClient:
    """Google Gemini implementation of :class:`LLMClient`."""

    DEFAULT_MODEL = "gemini-2.5-flash"

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        from google import genai

        self.model = model or os.getenv("GEMINI_MODEL") or self.DEFAULT_MODEL
        key = api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Export it or pass api_key=... to GeminiClient."
            )
        self._client = genai.Client(api_key=key)

    def extract(
        self,
        system_prompt: str,
        user_text: str,
        response_schema: type[BaseModel],
    ) -> BaseModel:
        from google.genai import types

        response = self._client.models.generate_content(
            model=self.model,
            contents=user_text,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=response_schema,
                temperature=0,
            ),
        )
        text = getattr(response, "text", None)
        if not text:
            raise RuntimeError("Gemini returned an empty response")
        return response_schema.model_validate_json(text)


__all__ = ["LLMClient", "FakeClient", "GeminiClient"]
