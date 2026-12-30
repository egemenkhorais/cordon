from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any
from pydantic import BaseModel, Field


class LLMRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    model: str | None = None
    temperature: float = 0.1
    output_schema: dict[str, Any] | None = None
    agent_task: str | None = None
    context_state: dict[str, Any] = Field(default_factory=dict)
    attempt: int = 1
    inject_fault: str | None = None
    simulate_latency: bool = True


class LLMResponse(BaseModel):
    provider: str
    model: str
    raw_text: str
    parsed_json: dict[str, Any] | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0


# Approximate USD per 1M tokens (input, output) for cost telemetry
MODEL_PRICING: dict[str, tuple[float, float]] = {
    "cordon-sim-v2": (0.15, 0.60),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "llama3.1:8b": (0.0, 0.0),
}


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    in_price, out_price = MODEL_PRICING.get(model, (0.20, 0.80))
    return round(
        (prompt_tokens / 1_000_000) * in_price
        + (completion_tokens / 1_000_000) * out_price,
        6,
    )


def estimate_tokens(text: str) -> int:
    return max(1, int(len(text.split()) * 1.35))


class BaseLLMProvider(ABC):
    provider_id: str = "base"

    @abstractmethod
    async def generate(self, req: LLMRequest) -> LLMResponse:
        ...
