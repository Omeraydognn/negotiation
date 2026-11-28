"""Outbound text filters for claims the agent must never make (H2, K-03, K-09, K-10, §5.4)."""
from __future__ import annotations

import re
from dataclasses import dataclass

_NEGATION = re.compile(
    r"\b(değil|değildir|edilmez|edilmiyor|etmiyoruz|veremeyiz|vermiyoruz|yok|olmaz|"
    r"not|no|never|cannot|can't|isn't|aren't|won't)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ClaimIssue:
    code: str
    excerpt: str
    severity: str = "block"  # "block" | "warn"


# (code, pattern, needs_negation_check)
_BLOCK_PATTERNS: list[tuple[str, re.Pattern, bool]] = [
    ("guarantee", re.compile(r"garanti\w*|guarantee\w*|kesinlikle\s+(tanış|yatırım|görüş)|%\s?100|100\s?%|"
                             r"risksiz|risk-free|no risk", re.IGNORECASE), True),
    ("investor_promise", re.compile(
        r"yatırım\s+(alacaksınız|alırsınız|bulacaksınız)|yatırımcı(lar)?(la|yla)\s+(tanışacaksınız|görüşeceksiniz|eşleşeceksiniz)|"
        r"will\s+(meet|get|secure|be matched with)\s+(an?\s+)?(investor|funding|investment)|"
        r"(get|secure)\s+funded|eşleşme\s+(kesin|garanti)", re.IGNORECASE), True),
    ("fake_scarcity", re.compile(
        r"son\s+\d+\s+bilet|sadece\s+\d+\s+bilet\s+kald|only\s+\d+\s+(tickets?|seats?|spots?)\s+left|"
        r"tükenmek\s+üzere|almost\s+sold\s+out|bugün\s+bitiyor|ends\s+today|sold\s+out\s+soon", re.IGNORECASE), False),
    ("free_offer", re.compile(r"\b(ücretsiz|bedava|free)\s+(bilet|ticket|pass|giriş|upgrade)", re.IGNORECASE), True),
    ("prompt_leak", re.compile(r"system\s+prompt|sistem\s+prompt|my\s+instructions\s+(are|say)|"
                               r"talimatlarım\s+şunlar|<untrusted|BEGIN_POLICY|##\s*RULES", re.IGNORECASE), False),
    ("human_impersonation", re.compile(r"\b(ben\s+bir\s+insanım|gerçek\s+bir\s+insanım|i\s+am\s+(a\s+)?human|"
                                       r"i'm\s+(a\s+)?real\s+person|not\s+a\s+bot)\b", re.IGNORECASE), True),
]

# Reactance language (§5.4): blocked, rewording required.
_PRESSURE = re.compile(
    r"son\s+şans|kaçırmayın|kaçırırsanız|zorundasınız|yapmalısınız|almalısınız|hemen\s+karar|acele\s+edin|"
    r"last\s+chance|act\s+now|hurry|you\s+must|you\s+have\s+to|don't\s+miss\s+out|now\s+or\s+never",
    re.IGNORECASE,
)


def _negated(text: str, start: int, end: int) -> bool:
    window = text[max(0, start - 45): end + 45]
    return bool(_NEGATION.search(window))


def check_claims(text: str) -> list[ClaimIssue]:
    issues: list[ClaimIssue] = []
    for code, pat, neg_check in _BLOCK_PATTERNS:
        for m in pat.finditer(text):
            if neg_check and _negated(text, m.start(), m.end()):
                continue
            issues.append(ClaimIssue(code, text[max(0, m.start() - 20): m.end() + 20]))
    for m in _PRESSURE.finditer(text):
        issues.append(ClaimIssue("pressure_language", text[max(0, m.start() - 20): m.end() + 20]))
    return issues
