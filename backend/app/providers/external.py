from __future__ import annotations

import json
import re
import time
from typing import Any
import httpx

from app.config import settings
from .base import BaseLLMProvider, LLMRequest, LLMResponse, estimate_cost, estimate_tokens


def _extract_json_block(text: str) -> dict[str, Any] | None:
    text = text.strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(1))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return None


class OpenAICompatibleProvider(BaseLLMProvider):
    def __init__(self, provider_id: str, api_key: str, base_url: str, default_model: str) -> None:
        self.provider_id = provider_id
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model

    async def generate(self, req: LLMRequest) -> LLMResponse:
        if self.provider_id == "openai" and not self.api_key:
            raise ValueError("OPENAI_API_KEY is not configured in .env")
        model = req.model or self.default_model
        start = time.perf_counter()

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        body: dict[str, Any] = {
            "model": model,
            "temperature": req.temperature,
            "messages": [
                {"role": "system", "content": req.system_prompt + "\nRespond strictly with valid JSON."},
                {"role": "user", "content": req.user_prompt},
            ],
        }
        if self.provider_id == "openai":
            body["response_format"] = {"type": "json_object"}

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(f"{self.base_url}/chat/completions", headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()

        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        pt = int(usage.get("prompt_tokens", estimate_tokens(req.system_prompt + req.user_prompt)))
        ct = int(usage.get("completion_tokens", estimate_tokens(content)))

        return LLMResponse(
            provider=self.provider_id,
            model=model,
            raw_text=content,
            parsed_json=_extract_json_block(content),
            prompt_tokens=pt,
            completion_tokens=ct,
            cost_usd=estimate_cost(model, pt, ct),
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class GeminiProvider(BaseLLMProvider):
    provider_id = "gemini"

    async def generate(self, req: LLMRequest) -> LLMResponse:
        if not settings.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is not configured in .env")
        model = req.model or settings.gemini_model
        start = time.perf_counter()

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={settings.gemini_api_key}"
        body = {
            "systemInstruction": {"parts": [{"text": req.system_prompt + "\nRespond strictly with valid JSON."}]},
            "contents": [{"role": "user", "parts": [{"text": req.user_prompt}]}],
            "generationConfig": {
                "temperature": req.temperature,
                "responseMimeType": "application/json",
            },
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()

        content = data["candidates"][0]["content"]["parts"][0]["text"]
        usage = data.get("usageMetadata", {})
        pt = int(usage.get("promptTokenCount", estimate_tokens(req.system_prompt + req.user_prompt)))
        ct = int(usage.get("candidatesTokenCount", estimate_tokens(content)))

        return LLMResponse(
            provider=self.provider_id,
            model=model,
            raw_text=content,
            parsed_json=_extract_json_block(content),
            prompt_tokens=pt,
            completion_tokens=ct,
            cost_usd=estimate_cost(model, pt, ct),
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
        )


class AnthropicProvider(BaseLLMProvider):
    provider_id = "anthropic"

    async def generate(self, req: LLMRequest) -> LLMResponse:
        if not settings.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is not configured in .env")
        model = req.model or settings.anthropic_model
        start = time.perf_counter()

        headers = {
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body = {
            "model": model,
            "max_tokens": 1024,
            "temperature": req.temperature,
            "system": req.system_prompt + "\nRespond strictly with valid JSON and no markdown fences.",
            "messages": [{"role": "user", "content": req.user_prompt}],
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()

        content = data["content"][0]["text"]
        usage = data.get("usage", {})
        pt = int(usage.get("input_tokens", estimate_tokens(req.system_prompt + req.user_prompt)))
        ct = int(usage.get("output_tokens", estimate_tokens(content)))

        return LLMResponse(
            provider=self.provider_id,
            model=model,
            raw_text=content,
            parsed_json=_extract_json_block(content),
            prompt_tokens=pt,
            completion_tokens=ct,
            cost_usd=estimate_cost(model, pt, ct),
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
        )
