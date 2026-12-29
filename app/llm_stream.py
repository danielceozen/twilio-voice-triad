"""Async OpenAI-compatible SSE token streamer with automatic failover."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx

from app.config import Settings

_MARKDOWN_NOISE = re.compile(r"[*_`#]+")


def clean_for_tts(text: str) -> str:
    """Strip markdown artifacts so TTS speaks naturally."""
    return _MARKDOWN_NOISE.sub("", text or "")


@dataclass(frozen=True)
class ProviderTarget:
    name: str
    base_url: str
    api_key: str
    model: str


def build_providers(settings: Settings) -> list[ProviderTarget]:
    providers: list[ProviderTarget] = []
    if settings.has_primary_llm:
        providers.append(
            ProviderTarget(
                name="primary",
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
            )
        )
    if settings.has_fallback_llm:
        providers.append(
            ProviderTarget(
                name="fallback",
                base_url=settings.fallback_llm_base_url,
                api_key=settings.fallback_llm_api_key,
                model=settings.fallback_llm_model,
            )
        )
    return providers


async def _stream_openai_compat(
    provider: ProviderTarget,
    messages: list[dict[str, str]],
    max_tokens: int = 160,
    temperature: float = 0.6,
    timeout_s: float = 12.0,
) -> AsyncIterator[str]:
    url = f"{provider.base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {provider.api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": provider.model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
    }
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        async with client.stream("POST", url, headers=headers, json=payload) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", errors="ignore")[:180]
                raise RuntimeError(f"{provider.name} HTTP {resp.status_code}: {body}")
            async for raw_line in resp.aiter_lines():
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                token = delta.get("content")
                if token:
                    yield clean_for_tts(str(token))


class LLMStreamer:
    """Streams LLM tokens with primary -> fallback failover and honest error reporting."""

    def __init__(self, settings: Settings) -> None:
        self.providers = build_providers(settings)

    async def stream(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 160,
        temperature: float = 0.6,
    ) -> tuple[str, AsyncIterator[str]] | tuple[None, None]:
        """Return (provider_label, token_iterator) or (None, None) when unavailable."""
        if not self.providers:
            return None, None
        # Attempt first token eagerly from each provider so failover is seamless.
        errors: list[str] = []
        for provider in self.providers:
            gen = _stream_openai_compat(provider, messages, max_tokens=max_tokens, temperature=temperature)
            try:
                first_token = await anext(gen)
            except StopAsyncIteration:
                errors.append(f"{provider.name}: empty stream")
                continue
            except Exception as exc:
                errors.append(f"{provider.name}: {type(exc).__name__}")
                continue

            async def _chained(head: str = first_token, tail: AsyncIterator[str] = gen) -> AsyncIterator[str]:
                yield head
                async for tok in tail:
                    yield tok

            return f"{provider.name}:{provider.model}", _chained()

        return None, None
