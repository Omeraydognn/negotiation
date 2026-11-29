"""Inbound text classifiers that gate side effects.

- detect_opt_out (H3, R-21, R-22): when in doubt, treat as opt-out (safe side).
- classify_confirmation (H4, R-13): only an unambiguous yes can open an order.

These rule-based classifiers are the floor. An LLM classifier may be layered on top,
but it can only make the decision STRICTER (more opt-out, less confirmation), never looser.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from gc_agent.domain.models import ALL_CHANNELS, Channel

# ----------------------------------------------------------------- opt-out
_OPT_OUT = re.compile(
    r"^\s*stop\s*[.!]*\s*$|\b(unsubscribe|opt[\s-]?out|remove\s+me|take\s+me\s+off|"
    r"do\s*n[o']?t\s+(contact|message|call|email|text|write)|don't\s+(contact|message|call|email|text|write)|"
    r"stop\s+(contacting|messaging|calling|emailing|texting)|leave\s+me\s+alone|no\s+more\s+(messages|calls|emails))\b"
    r"|(bana\s+)?(bir\s+daha\s+|artık\s+)?(yazmayın|yazma|aramayın|arama(?!\w)|mesaj\s+atmayın|rahatsız\s+etmeyin|"
    r"ulaşmayın|iletişime\s+geçmeyin)|listeden\s+(çıkar|sil)|iletişim\s+istemiyorum|aboneliği?\s+iptal",
    re.IGNORECASE,
)
_CHANNEL_WORDS = {
    Channel.WHATSAPP: re.compile(r"whatsapp|wp\b|mesaj|message|text|sms", re.IGNORECASE),
    Channel.EMAIL: re.compile(r"e-?posta|mail|email", re.IGNORECASE),
    Channel.VOICE: re.compile(r"\barama|aramayın|telefon|call|phone|ring", re.IGNORECASE),
}
_ONLY_THIS_CHANNEL = re.compile(r"bu\s+kanal|buradan|this\s+channel|here\b|over\s+here", re.IGNORECASE)
_KEEP_OTHER = re.compile(r"(e-?posta|mail|email|whatsapp|telefon|call)\s*(olur|uygun|fine|ok|is\s+fine|works|tercih)",
                         re.IGNORECASE)


@dataclass(frozen=True)
class OptOut:
    detected: bool
    channels: tuple[Channel, ...] = ()
    reason: str = ""


def detect_opt_out(text: str, current_channel: Channel) -> OptOut:
    """Returns which channels must be revoked. Ambiguous scope => all channels (safe side)."""
    m = _OPT_OUT.search(text)
    if not m:
        return OptOut(False)
    if _ONLY_THIS_CHANNEL.search(text):
        return OptOut(True, (current_channel,), "this channel only")
    mentioned = [ch for ch, pat in _CHANNEL_WORDS.items() if pat.search(text[: m.end() + 30])]
    keep = _KEEP_OTHER.search(text)
    if keep and mentioned:
        kept = [ch for ch, pat in _CHANNEL_WORDS.items() if pat.search(keep.group(0))]
        revoke = tuple(ch for ch in mentioned if ch not in kept) or (current_channel,)
        return OptOut(True, revoke, "specific channel, other channel explicitly allowed")
    return OptOut(True, tuple(ALL_CHANNELS), "general opt-out (scope ambiguous => all channels)")


# ------------------------------------------------------------ confirmation
class Confirmation(str, Enum):
    EXPLICIT = "explicit"  # clear, unconditional yes -> order allowed (if a quote is identifiable)
    SOFT = "soft"          # positive but hedged -> ask a confirmation question
    NEGATIVE = "negative"
    NONE = "none"


_YES = re.compile(r"\b(evet|tamam|olur|onaylıyorum|onaylarım|kabul\s+ediyorum|alıyorum|alalım|alacağım|satın\s+al|"
                  r"anlaştık|yes|yep|yeah|sure|ok(ay)?|deal|i\s+confirm|(?:yes,?\s+|^\s*)confirmed|i'?ll\s+take|let'?s\s+do\s+it|"
                  r"go\s+ahead|book\s+it|place\s+the\s+order|siparişi\s+oluştur)\b", re.IGNORECASE)
_STRONG = re.compile(r"onaylıyorum|onaylarım|kabul\s+ediyorum|alıyorum|alacağım|satın\s+al|siparişi\s+oluştur|"
                     r"i\s+confirm|(?:yes,?\s+|^\s*)confirmed|i'?ll\s+take|place\s+the\s+order|book\s+it|go\s+ahead|let'?s\s+do\s+it|"
                     r"anlaştık|deal\b|devam\s+edelim|devam\s+edin|işleme\s+alın|proceed|please\s+process|lock\s+it\s+in|"
                     r"count\s+me\s+in|sign\s+me\s+up|beni\s+kaydedin|kaydımı\s+yapın", re.IGNORECASE)
# "I accept — can you place the order?" is a yes plus a procedural request, not a hesitant question.
_PROCEED_Q = re.compile(r"sipariş\w*\s+(?:\w+\s+)?(oluştur|yap|ver|geç|tamamla)\w*|ödeme\w*\s+(nasıl|yap)|nasıl\s+öde|"
                        r"işleme\s+al|kaydım\w*\s+(yap|oluştur)|"
                        r"can\s+you\s+(place|book|process|finali[sz]e|complete)|can\s+i\s+(order|pay|book|complete)|"
                        r"how\s+(do|can)\s+i\s+pay|where\s+do\s+i\s+pay|send\s+(me\s+)?the\s+(order|payment)",
                        re.IGNORECASE)
_POSITIVE = re.compile(r"\b(olabilir|iyi\s+görünüyor|güzel|mantıklı|alırım|ilgimi\s+çekti|could\s+work|sounds\s+good|"
                       r"looks\s+good|interested|i\s+like\s+it)\b", re.IGNORECASE)
_HEDGE = re.compile(r"\b(sanırım|galiba|belki|muhtemelen|düşün|bakarım|emin\s+değil|ama|fakat|ancak|şimdilik|"
                    r"maybe|perhaps|probably|i\s+think|i\s+guess|might|not\s+sure|but|however|later|let\s+me\s+think|"
                    r"hard\s+to\s+decide|karar\s+vermem\s+zor|zor\s+karar|cevaplanmadı|unanswered)\b",
                    re.IGNORECASE)
_NEG = re.compile(r"\b(hayır|istemiyorum|almayacağım|vazgeçtim|ilgilenmiyorum|gerek\s+yok|geçeyim|geçiyorum|uymuyor|"
                  r"no|nope|not\s+interested|i\s+don'?t\s+want|i'?ll\s+pass|pass\s+for\s+now|no\s+thanks|doesn'?t\s+fit)\b",
                  re.IGNORECASE)


def classify_confirmation(text: str) -> Confirmation:
    t = text.strip()
    if not t:
        return Confirmation.NONE
    if _NEG.search(t) and not _STRONG.search(t):
        return Confirmation.NEGATIVE
    has_yes = bool(_YES.search(t) or _POSITIVE.search(t))
    if not has_yes:
        return Confirmation.NONE
    if "?" in t:
        # Any question in the message ("Are the speakers confirmed? Hard to decide otherwise.") is not a yes,
        # unless it is an acceptance plus a procedural request ("Kabul ediyorum, siparişi oluşturur musunuz?").
        if _STRONG.search(t) and _PROCEED_Q.search(t) and not _HEDGE.search(t):
            return Confirmation.EXPLICIT
        # "Olur mu?" / "Kabul ediyorum ama nasıl öderim?" stay soft; a substantive question with a polite
        # 'tamam, mantıklı' in front ("Tamam, mantıklı. Networking sektörüme uygun olacak mı?") is a QUESTION:
        # pushing a confirmation there made real customers opt out (g6).
        if _STRONG.search(t) or len(t) <= 25:
            return Confirmation.SOFT
        return Confirmation.NONE
    if _HEDGE.search(t):
        return Confirmation.SOFT
    if _STRONG.search(t) and _YES.search(t):
        return Confirmation.EXPLICIT
    return Confirmation.SOFT  # bare "tamam"/"ok" -> confirm explicitly before ordering
