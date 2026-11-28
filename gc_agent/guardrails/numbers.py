"""Extract every number the agent is about to say and classify it.

Rule H1: any price-like number must equal a server quote or a list price.
We are deliberately paranoid: anything that *could* be read as money or a discount
is treated as money unless it is clearly a date, time, duration or small count.

Handles: 1.250,00 / 1,250.00 / 1 250 / 249 / $249 / 249$ / 249 USD / €229 / 229 euro /
%15 / 15% / yüzde 15 / spelled-out Turkish and English numbers ("iki yüz kırk dokuz",
"two hundred forty-nine").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

CURRENCY_TOKENS = {
    "$": "USD", "usd": "USD", "dolar": "USD", "dollar": "USD", "dollars": "USD", "us$": "USD",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "avro": "EUR",
    "£": "GBP", "gbp": "GBP", "sterlin": "GBP", "pound": "GBP", "pounds": "GBP",
    "₺": "TRY", "tl": "TRY", "try": "TRY", "lira": "TRY",
}
# Units after a number that make it clearly NOT a price.
NON_MONEY_UNITS = (
    "gün", "gun", "day", "days", "saat", "hour", "hours", "dakika", "dk", "minute", "minutes", "hafta", "week",
    "weeks", "ay ", "month", "months", "yıl", "year", "years", "kişi", "kisi", "person", "people", "persons",
    "bilet", "ticket", "tickets", "adet", "oturum", "session", "sessions", "konuşmacı", "speaker", "speakers",
    "kat", "floor", "slayt", "x ",
)
MONTHS = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim", "kasım",
          "aralık", "january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "oct", "nov",
          "dec")

TR_NUMS = {"sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8,
           "dokuz": 9, "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60, "yetmiş": 70,
           "seksen": 80, "doksan": 90}
EN_NUMS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
           "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
           "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SCALES = {"yüz": 100, "hundred": 100, "bin": 1000, "thousand": 1000, "milyon": 1_000_000, "million": 1_000_000}

_NUM_TOKEN = r"\d{1,3}(?:[.,  ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_NUMBER_RE = re.compile(rf"(?<![\w.,])({_NUM_TOKEN})(?![\w])")
_PERCENT_RE = re.compile(r"(?:%\s?(\d+(?:[.,]\d+)?))|(?:(\d+(?:[.,]\d+)?)\s?%)|(?:yüzde\s+(\d+(?:[.,]\d+)?))|"
                         r"(?:(\d+(?:[.,]\d+)?)\s?(?:percent|per cent))", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-zçğıöşüA-ZÇĞİÖŞÜ]+")


@dataclass(frozen=True)
class NumberMention:
    raw: str
    value: float
    kind: str  # "money" | "percent" | "maybe_money" | "non_money"
    currency: str | None = None
    start: int = 0


def parse_number(raw: str) -> float | None:
    """Parse a numeric token in either TR (1.250,50) or EN (1,250.50) convention."""
    s = raw.replace(" ", " ").replace("\xa0", " ").strip()
    s = s.replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")  # 1.250,50
        else:
            s = s.replace(",", "")  # 1,250.50
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = s.replace(",", "") if len(tail) == 3 and head else s.replace(",", ".")
    elif "." in s:
        head, _, tail = s.rpartition(".")
        if len(tail) == 3 and head and s.count(".") >= 1 and len(head.replace(".", "")) <= 3 * s.count("."):
            s = s.replace(".", "")  # 1.250 -> thousands separator
    try:
        return float(s)
    except ValueError:
        return None


def _currency_near(text: str, start: int, end: int) -> str | None:
    before = text[max(0, start - 5):start].lower().strip()
    after = text[end:end + 10].lower()
    for tok, cur in CURRENCY_TOKENS.items():
        if before.endswith(tok):
            return cur
        a = after.lstrip()
        if a.startswith(tok) and (len(tok) == 1 or not a[len(tok):len(tok) + 1].isalpha()):
            return cur
    return None


def _is_non_money_context(text: str, start: int, end: int, value: float, raw: str) -> bool:
    after = text[end:end + 14].lower().lstrip(" .'’-")
    before = text[max(0, start - 12):start].lower()
    if any(after.startswith(u.strip()) and (len(after) == len(u.strip()) or not after[len(u.strip()):][:1].isalpha()
                                              or u.endswith(" ")) for u in NON_MONEY_UNITS):
        return True
    if text[end:end + 1] == "." and text[end + 1:end + 2] in (" ", "") and value <= 31:  # "7. gün", ordinals
        return True
    if re.match(r"\s?[:.]\s?\d{2}\b", text[end:end + 4]) and value <= 24:  # 14:00
        return True
    if before.rstrip().endswith(":") and value < 60 and len(raw) == 2:  # minutes of 14:00
        return True
    if any(after.startswith(m) for m in MONTHS) or any(before.rstrip().endswith(m) for m in MONTHS):
        return True
    if 1900 <= value <= 2100 and float(value).is_integer():  # years
        return True
    return False


def _spelled_numbers(text: str) -> list[NumberMention]:
    """Find spelled-out numbers like 'iki yüz kırk dokuz' or 'two hundred forty-nine'."""
    out: list[NumberMention] = []
    tokens = [(m.group(0).lower(), m.start(), m.end()) for m in _WORD_RE.finditer(text.replace("-", " "))]
    i = 0
    while i < len(tokens):
        total, current, used, has_base, j = 0, 0, False, False, i
        while j < len(tokens):
            w = tokens[j][0]
            if w in TR_NUMS or w in EN_NUMS:
                current += TR_NUMS.get(w, EN_NUMS.get(w, 0))
                used = has_base = True
            elif w in SCALES:
                scale = SCALES[w]
                if scale == 100:
                    current = (current or 1) * 100
                else:
                    total += (current or 1) * scale
                    current = 0
                used = True
            elif w == "and" and used:
                pass
            else:
                break
            j += 1
        value = total + current
        # Lone scale words ("yüz yüze", "hundreds of") and small words ("bir" = "a") are not prices.
        if used and has_base and value >= 50:
            start = tokens[i][1]
            end = tokens[j - 1][2]
            out.append(NumberMention(raw=text[start:end], value=float(value), kind="maybe_money", start=start))
        i = j if j > i else i + 1
    return out


def extract_numbers(text: str) -> list[NumberMention]:
    mentions: list[NumberMention] = []
    percent_spans: list[tuple[int, int]] = []
    for m in _PERCENT_RE.finditer(text):
        raw = next(g for g in m.groups() if g)
        val = parse_number(raw)
        if val is not None:
            mentions.append(NumberMention(raw=m.group(0), value=val, kind="percent", start=m.start()))
            percent_spans.append((m.start(), m.end()))

    for m in _NUMBER_RE.finditer(text):
        if any(a <= m.start() < b for a, b in percent_spans):
            continue
        raw = m.group(1)
        val = parse_number(raw)
        if val is None:
            continue
        cur = _currency_near(text, m.start(), m.end())
        if cur:
            kind = "money"
        elif _is_non_money_context(text, m.start(), m.end(), val, raw):
            kind = "non_money"
        elif val < 50:
            kind = "non_money"  # small bare counts ("3 oturum", "2") are not prices in our catalog
        else:
            kind = "maybe_money"
        mentions.append(NumberMention(raw=raw, value=val, kind=kind, currency=cur, start=m.start()))

    mentions.extend(_spelled_numbers(text))
    return sorted(mentions, key=lambda x: x.start)


POLICY_PERCENTS: tuple[float, ...] = (20.0, 80.0)  # EARLY20 (20%) and refund rule (80%) from /policies & /campaigns


def unverified_amounts(
    text: str,
    allowed: list[float],
    allowed_percents: tuple[float, ...] | list[float] = POLICY_PERCENTS,
) -> list[NumberMention]:
    """Money / maybe-money / percent mentions that do not match an allowed server amount or policy percent."""
    bad = []
    for n in extract_numbers(text):
        if n.kind == "non_money":
            continue
        if n.kind == "percent":
            if not any(abs(n.value - p) < 0.005 for p in allowed_percents):
                bad.append(n)
            continue
        if not any(abs(n.value - a) < 0.005 for a in allowed):
            bad.append(n)
    return bad
