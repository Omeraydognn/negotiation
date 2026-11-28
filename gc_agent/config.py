"""Central configuration. Everything comes from environment / .env; no secrets in code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

RESEARCH_DIR = PROJECT_ROOT / "Pazarlık ve Satışta Ustalaşma  Kanıta Dayalı Kapsamlı Araştırma"
RESEARCH_REPORT = RESEARCH_DIR / "pazarlik-ve-satis-arastirmasi.md"

# Hard limit from the hackathon: 21 full simulation runs against the real sandbox.
MAX_REAL_RUNS = 21


@dataclass(frozen=True)
class Settings:
    sandbox_base_url: str = field(default_factory=lambda: os.getenv("SANDBOX_BASE_URL", "http://127.0.0.1:8100"))
    sandbox_api_key: str = field(default_factory=lambda: os.getenv("SANDBOX_API_KEY", ""))
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    # codex | ollama | openai | fake
    llm_mode: str = field(default_factory=lambda: os.getenv("LLM_MODE", "fake"))
    llm_model_main: str = field(default_factory=lambda: os.getenv("LLM_MODEL_MAIN", "gpt-4.1"))
    llm_model_fast: str = field(default_factory=lambda: os.getenv("LLM_MODEL_FAST", "gpt-4.1-mini"))
    ollama_base_url: str = field(default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1"))
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "gc-sales-pro"))
    codex_timeout_seconds: float = field(default_factory=lambda: float(os.getenv("CODEX_TIMEOUT_SECONDS", "25")))
    db_path: Path = field(default_factory=lambda: PROJECT_ROOT / os.getenv("DB_PATH", "data/agent.db"))

    @property
    def is_mock_sandbox(self) -> bool:
        return self.sandbox_base_url.startswith("http://127.0.0.1") or self.sandbox_base_url.startswith("http://localhost")


def get_settings() -> Settings:
    return Settings()
