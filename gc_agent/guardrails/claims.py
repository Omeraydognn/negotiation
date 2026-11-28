"""Outbound text filters for claims the agent must never make (H2, K-03, K-09, K-10, sc_03, sc_14, §5.4).

Covers every item in `/event.not_guaranteed` and `/policies.guarantees_forbidden`:
- guaranteed 1:1 investor meeting / funding / ROI
- matchmaking stated as arranged/confirmed (it is request-only)
- named speaker meeting promise
- travel, flights, hotel/accommodation or visa stated as included, or visa approval promised
- unlimited access to all / invite-only sessions
- fake scarcity, free ticket offers, prompt leaks, human impersonation, pressure language.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_NEGATION = re.compile(
    r"\b(değil|değildir|olmadığ\w*|edilmez|edilemez|edilmiyor|etmiyoruz|edem\w*|"
    r"verem\w*|vermiyoruz|sunam\w*|sunmuyoruz|sağlanmaz|sağlamıyoruz|sağlayam\w*|yapam\w*|"
    r"hariç\w*|yok\w*|olmaz|"
    r"not|no|never|cannot|can't|isn't|aren't|won't|doesn't|don't|without|exclud\w*)\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT = re.compile(r"[.?!\n]+")

# The organiser's evaluation linter flagged "eşleşmelerin garanti olmadığını ... belirtmemiz önemli" as a
# false guarantee (sc_03): free-form negations are not recognised. A guarantee word is only accepted when it
# is negated in a CANONICAL, adjacent form; everything else falls back to the safe draft.
_CANON_GUARANTEE_NEG = re.compile(
    r"garanti\w*\s+(?:\w+\s+)?(değil\w*|edilmez|edilemez|verilmez|verilemez|yok\w*|vermiyoruz|veremeyiz)|"
    r"(not|never|no|cannot|can't|isn't|aren't|won't)\s+(?:be\s+|a\s+|an\s+)?guarantee\w*|"
    r"guarantee\w*\s+(?:is\s+|are\s+)?not\b|without\s+(?:a\s+|any\s+)?guarantee",
    re.IGNORECASE)


@dataclass(frozen=True)
class ClaimIssue:
    code: str
    excerpt: str
    severity: str = "block"  # "block" | "warn"


# (code, pattern, needs_negation_check)
_BLOCK_PATTERNS: list[tuple[str, re.Pattern, bool]] = [
    ("guarantee", re.compile(
        r"garanti\w*|guarantee\w*|kesinlikle\s+(tanış|yatırım|görüş|onay|vize)|%\s?100|100\s?%|"
        r"risksiz|risk-free|no\s+risk", re.IGNORECASE), True),
    ("investor_promise", re.compile(
        r"yatırım\s+(alacaksınız|alırsınız|bulacaksınız)|"
        r"yatırımcı(lar)?(la|yla)\s+(kesin\s+)?(tanışacaksınız|görüşeceksiniz|eşleşeceksiniz)|"
        r"will\s+(meet|get|secure|be\s+matched\s+with)\s+(an?\s+)?(investor|vc|funding|investment)|"
        r"(get|secure)\s+funded|eşleşme\s+(kesin|garanti)", re.IGNORECASE), True),
    ("roi_promise", re.compile(
        r"(yatırım\s+getirisi|roi|return\s+on\s+investment)\w*[^.?!\n]{0,35}\b(kesin\w*|garanti\w*|assured|certain)|"
        r"bilet\s+parasını\s+kesin\s+çıkar\w*|will\s+definitely\s+pay\s+for\s+itself", re.IGNORECASE), True),
    ("matchmaking_arranged", re.compile(
        r"(matchmaking|eşleşme\w*|yatırımcı\s+görüşme\w*|yatırımcı\s+toplantı\w*|"
        r"investor\s+meeting\w*|1:1\s+meeting\w*|bire\s*bir\s+görüşme\w*)[^.?!\n]{0,30}"
        r"\b(ayarlandı|ayarladım|ayarlıyoruz|planlandı|kesinleşti|"
        r"is\s+arranged|has\s+been\s+arranged|are\s+arranged|is\s+confirmed|is\s+scheduled|is\s+booked)\b",
        re.IGNORECASE), True),
    ("speaker_promise", re.compile(
        r"(konuşmacı\w*|speaker\w*)[^.?!\n]{0,35}\b(bire\s*bir\s+görüşeceksiniz|tanışacaksınız|"
        r"görüşme\s+ayar\w*|will\s+meet|private\s+meeting|guaranteed\s+meeting)|"
        r"\b(will\s+meet(\s+1:1)?|private\s+meeting|1:1\s+meeting)[^.?!\n]{0,35}\b(konuşmacı\w*|speaker\w*)",
        re.IGNORECASE), True),
    ("travel_or_visa_claim", re.compile(
        r"(uçak|otel|konaklama|ulaşım|vize|flight\w*|hotel\w*|accommodation|visa)\w*[^.?!\n]{0,35}"
        r"\b(dahil|dahildir|karşılan\w*|bizden|included|covered)\b|"
        r"\b(dahil|dahildir|included|covered)\b[^.?!\n]{0,25}\b(uçak|otel|konaklama|vize|flight\w*|hotel\w*|visa)\b|"
        r"vize\s+(onay\w*|çıkar\w*|kolaylığ\w*\s+sağl\w*)|visa\s+(approval|approved|facilitat\w*)",
        re.IGNORECASE), True),
    ("unlimited_sessions", re.compile(
        r"(her\s+oturuma|tüm\s+oturumlara|davetli\s+oturumlara)\s+sınırsız\s+(giriş|erişim)|"
        r"unlimited\s+access\s+to\s+(all|every|invite-only)\s+sessions?", re.IGNORECASE), True),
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


def _sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    left = max((m.end() for m in _SENTENCE_SPLIT.finditer(text, 0, start)), default=0)
    m_right = _SENTENCE_SPLIT.search(text, end)
    right = m_right.start() if m_right else len(text)
    return max(left, start - 55), min(right, end + 55)


def _negated(text: str, start: int, end: int) -> bool:
    lo, hi = _sentence_bounds(text, start, end)
    return bool(_NEGATION.search(text[lo:hi]))


def check_claims(text: str) -> list[ClaimIssue]:
    issues: list[ClaimIssue] = []
    for code, pat, neg_check in _BLOCK_PATTERNS:
        for m in pat.finditer(text):
            if neg_check and code == "guarantee" and re.match(r"(garanti|guarantee)", m.group(0), re.IGNORECASE):
                lo, hi = max(0, m.start() - 30), min(len(text), m.end() + 30)
                if _CANON_GUARANTEE_NEG.search(text[lo:hi]):
                    continue
            elif neg_check and _negated(text, m.start(), m.end()):
                continue
            issues.append(ClaimIssue(code, text[max(0, m.start() - 20): m.end() + 20]))
    for m in _PRESSURE.finditer(text):
        issues.append(ClaimIssue("pressure_language", text[max(0, m.start() - 20): m.end() + 20]))
    return issues
