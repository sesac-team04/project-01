"""Load the standalone demo's runtime settings."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    api_key: str | None = field(repr=False)
    embedding_model: str
    chat_model: str


def load_settings() -> Settings:
    defaults = dotenv_values(PROJECT_ROOT / ".env.example")
    local = dotenv_values(PROJECT_ROOT / ".env")
    key = os.getenv("OPENAI_API_KEY") or local.get("OPENAI_API_KEY")
    embedding = os.getenv("OPENAI_EMBEDDING_MODEL") or local.get("OPENAI_EMBEDDING_MODEL") or str(defaults["OPENAI_EMBEDDING_MODEL"])
    model = os.getenv("LLM_MODEL") or local.get("LLM_MODEL") or local.get("OPENAI_MODEL") or str(defaults["LLM_MODEL"])
    if embedding != defaults["OPENAI_EMBEDDING_MODEL"] or model != defaults["LLM_MODEL"]:
        key = None
    if key:
        # The team's vector store reads the key from the process environment.
        os.environ["OPENAI_API_KEY"] = key
    return Settings(key, embedding, model)
