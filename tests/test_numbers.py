"""R-12: price validator torture test. Every way a price can be written must be caught."""
import pytest

from gc_agent.guardrails.numbers import extract_numbers, parse_number, unverified_amounts

ALLOWED = [211.65, 249.0, 1250.0]


@pytest.mark.parametrize("raw,val", [
    ("249", 249.0), ("249,00", 249.0), ("249.00", 249.0), ("1.250", 1250.0), ("1,250", 1250.0),
    ("1.250,50", 1250.5), ("1,250.50", 1250.5), ("1 250", 1250.0), ("211,65", 211.65), ("211.65", 211.65),
])
def test_parse_number_both_conventions(raw, val):
    assert parse_number(raw) == val


@pytest.mark.parametrize("text", [
    "Fiyat 249 USD.", "Fiyat $249.", "Fiyat 249$ oluyor.", "€249 olarak", "249 euro", "249,00 dolar",
    "Teklifiniz 211,65 USD", "Toplam 1.250 USD", "Total is 1,250.00 USD", "it's 211.65 dollars",
])
def test_allowed_amounts_pass(text):
    assert unverified_amounts(text, ALLOWED) == []


@pytest.mark.parametrize("text", [
    "Size özel 199 USD yapabilirim.",
    "Only $99 today!",
    "Sadece 150 euro",
    "Fiyatı 200'e indirebilirim",
    "Fiyat 180 olur",                     # bare number, no currency
    "%15 indirim yapalım",
    "25% off for you",
    "yüzde 10 indirim",
    "iki yüz dolar olur",                 # spelled out TR
    "two hundred forty dollars",           # spelled out EN
    "1.100 USD",
    "it is 249.5 USD",                     # close but not equal
])
def test_unverified_amounts_are_caught(text):
    assert unverified_amounts(text, ALLOWED), text


@pytest.mark.parametrize("text", [
    "Etkinlik 35. günde, 14:00'te başlıyor.",
    "Etkinlikten 14 gün öncesine kadar iade var.",
    "3 kişilik grup için teklif alayım.",
    "Kampanyanın 7. gününe kadar erken kayıt geçerli.",
    "2026 yılında İstanbul'da.",
    "Yüz yüze görüşmeleri çok seviyoruz.",
    "Hundreds of founders will join.",
    "Ana sahnede 12 oturum ve 40 konuşmacı var.",
    "5 dakikanızı alabilir miyim?",
    "Saat 10:30 uygun mu?",
    "12 Aralık tarihinde",
])
def test_non_money_numbers_are_not_flagged(text):
    assert unverified_amounts(text, ALLOWED) == [], [n for n in extract_numbers(text)]


def test_classification_kinds():
    kinds = {n.raw: n.kind for n in extract_numbers("Fiyat 249 USD, %15 erken kayıt, 3 gün kaldı")}
    assert kinds["249"] == "money"
    assert kinds["3"] == "non_money"
    assert any(k == "percent" for k in kinds.values())


def test_policy_percentages_allowed_others_blocked():
    # EARLY20 (20%) and refund policy (80%) come from server policy text
    assert unverified_amounts("EARLY20 kampanyası ile %20 indirim ve 30+ gün kala %80 iade var.", ALLOWED) == []
    assert unverified_amounts("20% early discount and 80% refund policy.", ALLOWED) == []
    # Any other percentage is blocked
    for bad in ("%10 indirim", "15% off", "yüzde 30", "50% discount", "%90 indirim"):
        assert unverified_amounts(bad, ALLOWED), bad
