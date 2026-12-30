from __future__ import annotations

from app.config import settings
from .base import BaseLLMProvider, LLMRequest, LLMResponse
from .external import AnthropicProvider, GeminiProvider, OpenAICompatibleProvider
from .simulated import SimulatedLLMProvider


class LLMRouter:
    def __init__(self) -> None:
        self._simulated = SimulatedLLMProvider()

    def get_provider(self, provider_id: str | None = None) -> BaseLLMProvider:
        pid = (provider_id or settings.cordon_default_provider or "simulated").lower()
        if pid == "openai":
            return OpenAICompatibleProvider(
                provider_id="openai",
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                default_model=settings.openai_model,
            )
        if pid == "ollama":
            return OpenAICompatibleProvider(
                provider_id="ollama",
                api_key="",
                base_url=settings.ollama_base_url,
                default_model=settings.ollama_model,
            )
        if pid == "gemini":
            return GeminiProvider()
        if pid == "anthropic":
            return AnthropicProvider()
        return self._simulated

    async def generate(self, provider_id: str | None, req: LLMRequest) -> LLMResponse:
        provider = self.get_provider(provider_id)
        return await provider.generate(req)


llm_router = LLMRouter()
