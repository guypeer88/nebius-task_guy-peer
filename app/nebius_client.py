from __future__ import annotations

import json
import re
from typing import Any

from openai import AsyncOpenAI, BadRequestError, NotFoundError
from pydantic import ValidationError

from app.config import Settings
from app.fallback import FallbackSummarizer
from app.models import RepoSnapshot, SummaryResponse, UpstreamAPIError
from app.prompt_builder import PromptBuilder
from app.sanitizer import OutputSanitizer


class NebiusSummarizer:
    _MODEL_FALLBACKS = (
        "meta-llama/Llama-3.3-70B-Instruct-fast",
        "meta-llama/Meta-Llama-3.1-8B-Instruct-fast",
        "Qwen/Qwen3-32B-fast",
    )

    def __init__(
        self,
        settings: Settings,
        sanitizer: OutputSanitizer,
        fallback: FallbackSummarizer,
        prompt_builder: PromptBuilder,
    ) -> None:
        self._settings = settings
        self._sanitizer = sanitizer
        self._fallback = fallback
        self._prompt_builder = prompt_builder
        self._client = AsyncOpenAI(
            api_key=settings.nebius_api_key,
            base_url=settings.nebius_base_url,
            timeout=settings.request_timeout_seconds,
        )
        self._active_model = settings.nebius_model

    async def summarize(self, snapshot: RepoSnapshot) -> SummaryResponse:
        if not self._settings.nebius_api_key:
            fallback = self._fallback.summarize(snapshot)
            return self._sanitizer.normalize(fallback, snapshot)

        messages = self._prompt_builder.build_messages(snapshot)

        first = await self._attempt(messages, snapshot)
        if first is not None:
            return first

        repair_messages = messages + [
            {
                "role": "user",
                "content": (
                "The previous output was invalid. Respond with valid JSON only and include "
                    "summary, technologies (array), structure (string). Keep summary/structure <= 500 characters "
                    "and each technologies item <= 500 characters."
                ),
            }
        ]

        second = await self._attempt(repair_messages, snapshot)
        if second is not None:
            return second

        fallback = self._fallback.summarize(snapshot)
        return self._sanitizer.normalize(fallback, snapshot)

    async def _attempt(self, messages: list[dict[str, str]], snapshot: RepoSnapshot) -> SummaryResponse | None:
        try:
            raw_content = await self._complete(messages)
        except UpstreamAPIError:
            return None

        data = self._extract_json(raw_content)
        if data is None:
            return None
        data = self._coerce_payload(data)

        try:
            candidate = SummaryResponse.model_validate(data)
        except ValidationError:
            return None

        return self._sanitizer.normalize(candidate, snapshot)

    async def _complete(self, messages: list[dict[str, str]]) -> str:
        models_to_try: list[str] = []
        seen: set[str] = set()
        for model in (self._active_model, *self._MODEL_FALLBACKS):
            if model and model not in seen:
                seen.add(model)
                models_to_try.append(model)

        last_exc: Exception | None = None
        for model in models_to_try:
            try:
                response = await self._client.chat.completions.create(
                    model=model,
                    temperature=0.1,
                    response_format={"type": "json_object"},
                    messages=messages,
                )
                self._active_model = model
                return self._extract_content(response)
            except Exception as exc:
                last_exc = exc
                message = str(exc).lower()
                is_not_found = isinstance(exc, NotFoundError) or "does not exist" in message
                is_bad_request = isinstance(exc, BadRequestError) or "response_format" in message
                if is_not_found:
                    continue
                # Some models may reject JSON mode; retry same model without response_format.
                if is_bad_request:
                    try:
                        response = await self._client.chat.completions.create(
                            model=model,
                            temperature=0.1,
                            messages=messages,
                        )
                        self._active_model = model
                        return self._extract_content(response)
                    except Exception as retry_exc:
                        last_exc = retry_exc
                        continue
                continue

        raise UpstreamAPIError("Nebius completion request failed.") from last_exc

    def _extract_content(self, response: Any) -> str:
        if not response.choices:
            raise UpstreamAPIError("Nebius completion returned no choices.")

        message = response.choices[0].message
        content = message.content
        if isinstance(content, str):
            return content

        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict):
                    text = item.get("text")
                    if isinstance(text, str):
                        parts.append(text)
            if parts:
                return "\n".join(parts)

        raise UpstreamAPIError("Nebius completion returned an unsupported content format.")

    def _extract_json(self, text: str) -> dict[str, Any] | None:
        normalized = text.strip()
        try:
            parsed = json.loads(normalized)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        decoder = json.JSONDecoder()
        for match in re.finditer(r"\{", text):
            start = match.start()
            try:
                parsed, _ = decoder.raw_decode(text[start:])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed

        return None

    def _coerce_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = dict(payload)

        technologies = result.get("technologies")
        if isinstance(technologies, str):
            cleaned = technologies.strip()
            result["technologies"] = [cleaned] if cleaned else []

        structure = result.get("structure")
        if isinstance(structure, list):
            parts = [item.strip() for item in structure if isinstance(item, str) and item.strip()]
            result["structure"] = " ".join(parts)

        return result
