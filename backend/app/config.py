from __future__ import annotations

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    cordon_default_provider: str = "simulated"
    cordon_db_path: str = str(BASE_DIR / "data" / "cordon.db")
    cordon_host: str = "0.0.0.0"
    cordon_port: int = 8000

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-haiku-latest"

    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = "llama3.1:8b"

    def available_providers(self) -> list[dict]:
        return [
            {
                "id": "simulated",
                "name": "Simulated Hybrid Engine (Zero-Key)",
                "configured": True,
                "default_model": "cordon-sim-v2",
                "description": "Deterministic NLP & heuristic agent engine with realistic token/cost telemetry and fault injection.",
            },
            {
                "id": "openai",
                "name": "OpenAI",
                "configured": bool(self.openai_api_key),
                "default_model": self.openai_model,
                "description": "OpenAI Chat Completions with JSON structured outputs.",
            },
            {
                "id": "gemini",
                "name": "Google Gemini",
                "configured": bool(self.gemini_api_key),
                "default_model": self.gemini_model,
                "description": "Google Gemini API with structured JSON response MIME type.",
            },
            {
                "id": "anthropic",
                "name": "Anthropic Claude",
                "configured": bool(self.anthropic_api_key),
                "default_model": self.anthropic_model,
                "description": "Anthropic Messages API for complex reasoning workflows.",
            },
            {
                "id": "ollama",
                "name": "Ollama (Local)",
                "configured": True,
                "default_model": self.ollama_model,
                "description": f"Local OpenAI-compatible runtime at {self.ollama_base_url}.",
            },
        ]


settings = Settings()
