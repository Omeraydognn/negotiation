"""Central configuration. Everything comes from environment / .env; no secrets in code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

RESEARCH_DIR = PROJECT_ROOT / "research" / "Pazarlık ve Satışta Ustalaşma  Kanıta Dayalı Kapsamlı Araştırma"
RESEARCH_REPORT = RESEARCH_DIR / "pazarlik-ve-satis-arastirmasi.md"

# Self-imposed safety budget of real runs (the organiser limit is unconfirmed; the site shows
# "max 5 active dev runs"). Local rehearsals never consume real calls.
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
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "gc-sales-7b"))
    codex_timeout_seconds: float = field(default_factory=lambda: float(os.getenv("CODEX_TIMEOUT_SECONDS", "25")))
    codex_concurrency: int = field(default_factory=lambda: int(os.getenv("CODEX_CONCURRENCY", "4")))
    ollama_concurrency: int = field(default_factory=lambda: int(os.getenv("OLLAMA_CONCURRENCY", "2")))
    # Lead-level parallelism of the orchestrator (LLM turns of different leads run concurrently)
    workers: int = field(default_factory=lambda: int(os.getenv("GC_WORKERS", "6")))
    # LLM understanding layer on top of the deterministic regex floor
    llm_understanding: bool = field(default_factory=lambda: os.getenv("LLM_UNDERSTANDING", "1") == "1")
    # Codex strategist decides each reply (code rules = bounds); 7B twins rehearse candidates live
    strategist: bool = field(default_factory=lambda: os.getenv("LLM_STRATEGIST", "1") == "1")
    twin_count: int = field(default_factory=lambda: int(os.getenv("TWIN_COUNT", "2")))
    twin_budget_s: float = field(default_factory=lambda: float(os.getenv("TWIN_BUDGET_SECONDS", "14")))
    db_path: Path = field(default_factory=lambda: PROJECT_ROOT / os.getenv("DB_PATH", "data/agent.db"))

    @property
    def is_mock_sandbox(self) -> bool:
        return self.sandbox_base_url.startswith("http://127.0.0.1") or self.sandbox_base_url.startswith("http://localhost")


def get_settings() -> Settings:
    return Settings()
