"""LLM Router — the single, thread-safe gateway to every LLM backend (agent AND test customers).

Why it exists (scale: 5 -> 1000 personas):
- Per-backend concurrency limits (Codex CLI subprocesses / Ollama GPU queue / OpenAI API).
- Circuit breaker: after N consecutive failures a backend is skipped for a cool-down window, so a
  dead or rate-limited backend costs ~0 s per turn instead of a full timeout on every message.
- Fallback cascade in a fixed order; the caller always gets either text or an exception it can
  handle by falling back to the deterministic RuleBrain (the agent never blocks on an LLM).
- Small LRU cache (identical classification prompts are common across 1000 leads).
- Live stats (calls, failures, p50/p95 latency per backend) for the run report.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable

from gc_agent.config import Settings, get_settings

log = logging.getLogger(__name__)


@dataclass
class _Breaker:
    fail_threshold: int = 3
    cooldown_s: float = 90.0
    consecutive: int = 0
    open_until: float = 0.0

    def available(self) -> bool:
        return time.time() >= self.open_until

    def ok(self) -> None:
        self.consecutive = 0

    def fail(self) -> None:
        self.consecutive += 1
        if self.consecutive >= self.fail_threshold:
            self.open_until = time.time() + self.cooldown_s
            self.consecutive = 0


@dataclass
class _Stats:
    calls: int = 0
    failures: int = 0
    skipped_open: int = 0
    latencies: list[float] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        lat = sorted(self.latencies)
        pick = (lambda q: round(lat[min(len(lat) - 1, int(q * len(lat)))], 2)) if lat else (lambda q: None)
        return {"calls": self.calls, "failures": self.failures, "skipped_open": self.skipped_open,
                "p50_s": pick(0.5), "p95_s": pick(0.95)}


BackendFn = Callable[[str, str, int, float], str]  # (system, user, max_tokens, temperature) -> text


class LLMRouter:
    def __init__(self, settings: Settings | None = None, *, backends: list[tuple[str, BackendFn, int]] | None = None,
                 cache_size: int = 4096):
        self.settings = settings or get_settings()
        self._backends: list[tuple[str, BackendFn, threading.BoundedSemaphore]] = []
        for name, fn, conc in (backends if backends is not None else self._default_backends()):
            self._backends.append((name, fn, threading.BoundedSemaphore(max(1, conc))))
        self._breakers: dict[str, _Breaker] = defaultdict(_Breaker)
        self._stats: dict[str, _Stats] = defaultdict(_Stats)
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, str] = OrderedDict()
        self._cache_size = cache_size
        self.cache_hits = 0

    # ------------------------------------------------------------ backends
    def _default_backends(self) -> list[tuple[str, BackendFn, int]]:
        mode = (self.settings.llm_mode or "fake").lower()
        out: list[tuple[str, BackendFn, int]] = []
        if mode == "fake":
            return out
        if mode == "openai" and self.settings.openai_api_key:
            out.append(("openai", self._openai_fn(), 16))
        if mode == "codex":
            out.append(("codex", self._codex_fn(), int(self.settings.codex_concurrency)))
        if mode in ("codex", "ollama", "openai"):
            out.append((f"ollama:{self.settings.ollama_model}", self._ollama_fn(), int(self.settings.ollama_concurrency)))
        return out

    def _openai_fn(self) -> BackendFn:
        from openai import OpenAI
        client = OpenAI(api_key=self.settings.openai_api_key, timeout=20.0, max_retries=1)

        def fn(system: str, user: str, max_tokens: int, temperature: float) -> str:
            r = client.chat.completions.create(model=self.settings.llm_model_fast, temperature=temperature,
                                               max_tokens=max_tokens,
                                               messages=[{"role": "system", "content": system},
                                                         {"role": "user", "content": user}])
            return (r.choices[0].message.content or "").strip()
        return fn

    def _codex_fn(self) -> BackendFn:
        from gc_agent.agent.llm_brain import run_codex_prompt
        timeout = float(self.settings.codex_timeout_seconds)

        def fn(system: str, user: str, max_tokens: int, temperature: float) -> str:
            return run_codex_prompt(f"{system}\n\n{user}", timeout=timeout).strip()
        return fn

    def _ollama_fn(self) -> BackendFn:
        from openai import OpenAI
        client = OpenAI(base_url=self.settings.ollama_base_url, api_key="ollama", timeout=60.0, max_retries=0)
        model = self.settings.ollama_model

        def fn(system: str, user: str, max_tokens: int, temperature: float) -> str:
            r = client.chat.completions.create(model=model, temperature=temperature, max_tokens=max_tokens,
                                               messages=[{"role": "system", "content": system},
                                                         {"role": "user", "content": user}])
            return (r.choices[0].message.content or "").strip()
        return fn

    # --------------------------------------------------------------- calls
    @property
    def enabled(self) -> bool:
        return bool(self._backends)

    def any_available(self) -> bool:
        return any(self._breakers[n].available() for n, _, _ in self._backends)

    def complete(self, system: str, user: str, *, max_tokens: int = 300, temperature: float = 0.2,
                 purpose: str = "", cache: bool = True) -> tuple[str, str]:
        """Return `(text, backend)`; raise RuntimeError if every backend failed or is open."""
        ck = hashlib.sha256(f"{purpose}\x00{system}\x00{user}\x00{temperature}".encode()).hexdigest()
        if cache:
            with self._lock:
                if ck in self._cache:
                    self._cache.move_to_end(ck)
                    self.cache_hits += 1
                    return self._cache[ck], "cache"
        errors: list[str] = []
        for name, fn, sem in self._backends:
            br = self._breakers[name]
            st = self._stats[name]
            if not br.available():
                with self._lock:
                    st.skipped_open += 1
                errors.append(f"{name}:open")
                continue
            t0 = time.time()
            try:
                with sem:
                    text = fn(system, user, max_tokens, temperature)
                if not text:
                    raise RuntimeError("empty")
            except Exception as exc:  # noqa: BLE001 - any backend failure cascades
                with self._lock:
                    st.calls += 1
                    st.failures += 1
                    br.fail()
                errors.append(f"{name}:{type(exc).__name__}")
                log.warning("LLM backend %s failed for %s: %s", name, purpose, str(exc)[:160])
                continue
            with self._lock:
                st.calls += 1
                st.latencies.append(time.time() - t0)
                br.ok()
                if cache:
                    self._cache[ck] = text
                    if len(self._cache) > self._cache_size:
                        self._cache.popitem(last=False)
            return text, name
        raise RuntimeError("; ".join(errors) or "no_llm_backend")

    def complete_json(self, system: str, user: str, **kw: Any) -> tuple[dict, str]:
        text, backend = self.complete(system, user, **kw)
        return parse_json_object(text), backend

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {"backends": {n: self._stats[n].as_dict() for n, _, _ in self._backends},
                    "cache_hits": self.cache_hits}


def parse_json_object(text: str) -> dict:
    """Extract the first JSON object from an LLM reply (tolerates ```json fences and prose)."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        v = json.loads(t)
        if isinstance(v, dict):
            return v
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", t, re.DOTALL)
    if not m:
        raise ValueError("no_json_object")
    v = json.loads(m.group(0))
    if not isinstance(v, dict):
        raise ValueError("json_not_object")
    return v


_SHARED: LLMRouter | None = None
_SHARED_LOCK = threading.Lock()


def shared_router(settings: Settings | None = None) -> LLMRouter:
    """Process-wide router so breakers/limits/cache are shared by every brain and simulator."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = LLMRouter(settings)
        return _SHARED
