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

    def quota(self, cooldown_s: float = 1800.0) -> None:
        """Usage/rate limit hit: retrying in 90 s just burns calls; park the backend for a long time."""
        self.open_until = time.time() + cooldown_s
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
    quota_hits: int = 0
    latencies: list[float] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        lat = sorted(self.latencies)
        pick = (lambda q: round(lat[min(len(lat) - 1, int(q * len(lat)))], 2)) if lat else (lambda q: None)
        return {"calls": self.calls, "failures": self.failures, "skipped_open": self.skipped_open,
                "quota_hits": self.quota_hits,
                "p50_s": pick(0.5), "p95_s": pick(0.95)}


BackendFn = Callable[..., str]  # (system, user, max_tokens, temperature, *, purpose, json_mode) -> text

_QUOTA_RE = re.compile(r"usage limit|rate.?limit|quota|429|too many requests|insufficient_quota|limit reached",
                       re.IGNORECASE)

# Which backend family serves which purpose first. Every AGENT decision (understanding, price-move
# analysis, customer-facing wording) goes to the strongest model (Codex) first; the local 7B only takes
# over when Codex is unavailable or its usage limit is hit (breaker parks Codex for 30 min).
# Only the LOCAL TEST customers run on 7B first, so tests never spend Codex quota.
# Override per purpose with LLM_ORDER_<PURPOSE>=ollama,codex (e.g. LLM_ORDER_UNDERSTAND).
_AGENT_FIRST = ("openai", "codex", "ollama")
PURPOSE_ORDER = {
    "understand": _AGENT_FIRST,
    "negotiation_analyst": _AGENT_FIRST,
    "compose": _AGENT_FIRST,
    "strategist": _AGENT_FIRST,
    "strategist_voice": ("openai", "codex"),  # live call: no slow local fallback
    "review": ("openai", "codex"),  # never the local 7B: its context cannot hold a full review
    "customer": ("ollama", "codex", "openai"),
    "twin": ("ollama",),  # live twin rehearsals: local 7B ONLY, never spend Codex quota
}


class BackendBusy(RuntimeError):
    """All slots of a backend are taken longer than the purpose allows (e.g. a live voice turn)."""


EXCLUSIVE_PURPOSES = {"twin", "review", "strategist_voice"}
# Live voice sessions time out after ~60 s (real sandbox): bound both the queue wait and the call itself.
PURPOSE_TIMEOUT_S = {"strategist_voice": 22.0}
PURPOSE_QUEUE_WAIT_S = {"strategist_voice": 4.0}


def _order_for(purpose: str) -> tuple[str, ...] | None:
    import os
    env = os.getenv(f"LLM_ORDER_{purpose.upper()}")
    if env:
        return tuple(x.strip() for x in env.split(",") if x.strip())
    return PURPOSE_ORDER.get(purpose)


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

    def _ordered(self, purpose: str) -> list[tuple[str, BackendFn, threading.BoundedSemaphore]]:
        order = _order_for(purpose)
        if not order:
            return list(self._backends)
        rank = {fam: i for i, fam in enumerate(order)}
        pool = self._backends
        if purpose in EXCLUSIVE_PURPOSES:  # e.g. twins: only the listed families, never Codex
            pool = [b for b in self._backends if b[0].split(":", 1)[0] in rank]
        return sorted(pool, key=lambda b: rank.get(b[0].split(":", 1)[0], 99))

    def _openai_fn(self) -> BackendFn:
        from openai import OpenAI
        client = OpenAI(api_key=self.settings.openai_api_key, timeout=20.0, max_retries=1)

        def fn(system: str, user: str, max_tokens: int, temperature: float, **_: Any) -> str:
            r = client.chat.completions.create(model=self.settings.llm_model_fast, temperature=temperature,
                                               max_tokens=max_tokens,
                                               messages=[{"role": "system", "content": system},
                                                         {"role": "user", "content": user}])
            return (r.choices[0].message.content or "").strip()
        return fn

    def _codex_fn(self) -> BackendFn:
        from gc_agent.agent.llm_brain import run_codex_prompt
        timeout = float(self.settings.codex_timeout_seconds)

        def fn(system: str, user: str, max_tokens: int, temperature: float, *, purpose: str = "", **_: Any) -> str:
            # Offline reviews read whole transcripts / distil dozens of lessons: allow far more time
            t = max(timeout, 240.0) if purpose == "review" else PURPOSE_TIMEOUT_S.get(purpose, timeout)
            return run_codex_prompt(f"{system}\n\n{user}", timeout=t).strip()
        return fn

    def _ollama_fn(self) -> BackendFn:
        """Native /api/chat: real num_ctx, JSON mode and keep_alive (the OpenAI-compat route has none)."""
        import httpx
        base = self.settings.ollama_base_url.rstrip("/")
        base = base[:-3] if base.endswith("/v1") else base
        model = self.settings.ollama_model
        http = httpx.Client(base_url=base, timeout=90.0)
        baked = model.startswith("gc-sales")  # doctrine lives in the Modelfile SYSTEM

        def fn(system: str, user: str, max_tokens: int, temperature: float, *, purpose: str = "",
               json_mode: bool = False) -> str:
            msgs = []
            # compose on a gc-sales-* model: keep the compact baked doctrine (a system message would
            # REPLACE it). Other purposes (classifier, customer role-play) bring their own system.
            if system and not (baked and purpose == "compose"):
                msgs.append({"role": "system", "content": system})
            msgs.append({"role": "user", "content": user})
            body: dict[str, Any] = {"model": model, "stream": False, "keep_alive": "2h", "messages": msgs,
                                    "options": {"temperature": temperature, "num_predict": max_tokens,
                                                "num_ctx": 8192}}
            if json_mode:
                body["format"] = "json"
            r = http.post("/api/chat", json=body)
            r.raise_for_status()
            return ((r.json().get("message") or {}).get("content") or "").strip()
        return fn

    def warmup(self) -> dict[str, Any]:
        """Load local models into memory before the run (first call otherwise takes ~60 s)."""
        out: dict[str, Any] = {}
        for name, fn, _ in self._backends:
            if not name.startswith("ollama"):
                continue
            t0 = time.time()
            try:
                fn("", "ok", 1, 0.0, purpose="warmup")
                out[name] = round(time.time() - t0, 1)
            except Exception as exc:  # noqa: BLE001
                out[name] = f"failed: {type(exc).__name__}"
        return out

    # --------------------------------------------------------------- calls
    @property
    def enabled(self) -> bool:
        return bool(self._backends)

    def any_available(self) -> bool:
        return any(self._breakers[n].available() for n, _, _ in self._backends)

    def complete(self, system: str, user: str, *, max_tokens: int = 300, temperature: float = 0.2,
                 purpose: str = "", cache: bool = True, json_mode: bool = False) -> tuple[str, str]:
        """Return `(text, backend)`; raise RuntimeError if every backend failed or is open."""
        ck = hashlib.sha256(f"{purpose}\x00{system}\x00{user}\x00{temperature}".encode()).hexdigest()
        if cache:
            with self._lock:
                if ck in self._cache:
                    self._cache.move_to_end(ck)
                    self.cache_hits += 1
                    return self._cache[ck], "cache"
        errors: list[str] = []
        for name, fn, sem in self._ordered(purpose):
            br = self._breakers[name]
            st = self._stats[name]
            if not br.available():
                with self._lock:
                    st.skipped_open += 1
                errors.append(f"{name}:open")
                continue
            t0 = time.time()
            try:
                wait = PURPOSE_QUEUE_WAIT_S.get(purpose)
                if wait is not None and not sem.acquire(timeout=wait):
                    raise BackendBusy(f"{name} busy (queue wait > {wait}s for {purpose})")
                if wait is None:
                    sem.acquire()
                try:
                    try:
                        text = fn(system, user, max_tokens, temperature, purpose=purpose, json_mode=json_mode)
                    except TypeError:  # simple test backends: (system, user, max_tokens, temperature)
                        text = fn(system, user, max_tokens, temperature)
                finally:
                    sem.release()
                if not text:
                    raise RuntimeError("empty")
            except Exception as exc:  # noqa: BLE001 - any backend failure cascades
                with self._lock:
                    st.calls += 1
                    st.failures += 1
                    if isinstance(exc, BackendBusy):
                        pass  # capacity, not a fault: never trips the breaker
                    elif _QUOTA_RE.search(str(exc)):
                        br.quota()
                        st.quota_hits += 1
                    else:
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
        text, backend = self.complete(system, user, json_mode=True, **kw)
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
