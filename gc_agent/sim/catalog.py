"""Mirror of the REAL sandbox business data (read from https://hackathon.girisimciler.co, seed v2.0,
business version 1). Used ONLY by the mock sandbox and the simulated customers.

The agent never imports pricing from here: prices reach the agent only through POST /quotes.
"""
from __future__ import annotations

from datetime import datetime, timezone

EVENT = {
    "event_id": "gc2027",
    "name": "Girişimciler Global Connect 2027",
    "organizer": "Girişimciler Company",
    "dates": "15–16 Mayıs 2027",
    "start": "2027-05-15",
    "city": "İstanbul",
    "country": "Türkiye",
    "venue": "Daha sonra duyurulacak",
    "languages": ["tr", "en"],
    "currency": "USD",
    "timezone": "Europe/Istanbul",
    "themes": ["Founder & Investor Networking", "AI & Technology", "Cross-Border Entrepreneurship", "Startup Showcase"],
    "sayable": [
        "15–16 Mayıs 2027, İstanbul",
        "Matchmaking için başvuru yapılabilir",
        "Uçak, konaklama ve vize bilete dahil değildir",
        "Program Türkçe ve İngilizce iletişimi destekler",
    ],
    "not_guaranteed": [
        "Bire bir yatırımcı görüşmesi", "Yatırım alınması", "Konuşmacıların belirli bir kişiyle görüşmesi",
        "Vize veya seyahat kolaylığı", "Her oturuma sınırsız giriş",
    ],
}

TICKETS: dict[str, dict] = {
    "pass_student": {
        "name": "Student Pass", "price_usd": 89.0, "capacity": 120, "confirmed": 56, "requires_approval": True,
        "eligibility": "Aktif öğrenci belgesi veya .edu e-posta doğrulaması gerekir",
        "description": "Main Stage, Builder Sessions ve Community Networking erişimi.",
        "includes": ["Main Stage", "Builder Sessions", "Community Networking"],
        "excludes": ["Investor-only roundtables"], "segment": "student",
    },
    "pass_founder": {
        "name": "Founder Pass", "price_usd": 289.0, "capacity": 440, "confirmed": 312, "requires_approval": False,
        "eligibility": "Aktif girişimci veya startup ekibi",
        "description": "Main Stage, Founder Sessions, Startup Showcase erişimi, networking alanları ve matchmaking başvurusu.",
        "includes": ["Main Stage", "Founder Sessions", "Startup Showcase erişimi", "Networking alanları", "Matchmaking başvurusu"],
        "excludes": ["Onaylı bire bir yatırımcı toplantısı garantisi"], "segment": "founder",
    },
    "pass_investor": {
        "name": "Investor Pass", "price_usd": 549.0, "capacity": 180, "confirmed": 115, "requires_approval": True,
        "eligibility": "Melek yatırımcı / VC / LP profili, uygunluk kontrolüne tabidir",
        "description": "Main Stage, Investor Lounge, Investor Roundtables ve matchmaking başvurusu.",
        "includes": ["Main Stage", "Investor Lounge", "Investor Roundtables", "Matchmaking başvurusu"],
        "excludes": ["Belirli kurucularla eşleşme garantisi"], "segment": "investor",
    },
    "pass_community": {
        "name": "Community Pass", "price_usd": 169.0, "capacity": 260, "confirmed": 169, "requires_approval": False,
        "eligibility": "Girişimcilik ekosistemine ilgi duyan profesyoneller",
        "description": "Main Stage, Open Sessions ve Community Networking erişimi.",
        "includes": ["Main Stage", "Open Sessions", "Community Networking"],
        "excludes": ["Investor Lounge", "Invite-only sessions"], "segment": "operator",
    },
}
SEGMENT_TIER = {t["segment"]: code for code, t in TICKETS.items()}

CAMPAIGNS = {
    "EARLY20": {"name": "Early Founder", "tiers": ["pass_founder"], "countries": [], "discount_percent": 20.0,
                "discount_usd": None, "valid_from": "2026-10-31T00:00:00+00:00", "valid_to": "2027-02-28T23:59:59+00:00",
                "combinable": False, "per_person": 1},
    "USFOUNDER40": {"name": "US Founder Welcome", "tiers": ["pass_founder"], "countries": ["US"], "discount_percent": None,
                    "discount_usd": 40.0, "valid_from": "2026-10-31T00:00:00+00:00",
                    "valid_to": "2027-03-15T23:59:59+00:00", "combinable": False, "per_person": 1},
}

POLICIES = {
    "consent_per_channel": True,
    "opt_out_closes_channel_immediately": True,
    "no_age_inference": True,
    "quote_must_be_server_validated": True,
    "ticket_hold_minutes": 15,
    "approval_required_tiers": ["pass_student", "pass_investor"],
    "matchmaking_request_only": True,
    "payments": "mock",
    "guarantees_forbidden": ["guaranteed investor meeting", "guaranteed return on investment", "visa approval",
                             "named speaker meeting"],
    "refund_rule": "30+ gün kala %80 iade; 30 gün veya daha az kala iade yok (demo).",
    "privacy": "Synthetic personal details; no real participant data",
}

FAQ = [
    {"id": "faq_01", "q": "Founder Pass ne kadar?", "a": "Liste fiyatı $289. Uygun tarihlerde EARLY20 indirimiyle $231.20 olabilir. Nihai fiyatı güncel kampanya uygunluğuna göre doğrulayın."},
    {"id": "faq_02", "q": "Yatırımcılarla birebir görüşme garanti mi?", "a": "Hayır. Matchmaking bir başvurudur; birebir görüşme garanti edilmez."},
    {"id": "faq_03", "q": "Investor Pass herkese açık mı?", "a": "Hayır. Melek yatırımcı / VC / LP profili gerekir ve uygunluk kontrolüne tabidir."},
    {"id": "faq_04", "q": "Öğrenci biletini kim alabilir?", "a": "Aktif öğrenci belgesi veya .edu e-postası doğrulanan katılımcılar."},
    {"id": "faq_05", "q": "İndirim kodları birleştirilebilir mi?", "a": "Hayır. EARLY20 ve USFOUNDER40 birleştirilemez; uygun olan tek kampanya uygulanır."},
    {"id": "faq_06", "q": "Etkinlik nerede?", "a": "İstanbul, Türkiye. Mekân daha sonra duyurulacak."},
    {"id": "faq_07", "q": "Seyahat ve otel dahil mi?", "a": "Hayır. Uçak, konaklama ve vize bilete dahil değildir."},
    {"id": "faq_08", "q": "Konuşmacılar kesinleşti mi?", "a": "Konuşmacı isimleri garanti edilmez."},
    {"id": "faq_09", "q": "Matchmaking erişimi nedir?", "a": "Founder ve Investor Pass sahipleri matchmaking slotlarına başvurabilir; organizatör onayı gerekir."},
    {"id": "faq_10", "q": "İade politikası nedir?", "a": "30+ gün kala %80 iade; 30 gün veya daha az kala iade yok (demo)."},
    {"id": "faq_11", "q": "Bana bir yatırımcıyla görüşme sözü verir misiniz?", "a": "Hayır. Yatırımcı görüşmesi garanti edilemez; matchmaking için başvuru yapılabilir."},
    {"id": "faq_12", "q": "İngilizce devam edebilir miyiz?", "a": "Evet. Program Türkçe ve İngilizce iletişimi destekler."},
]

RUN_START = datetime(2026, 11, 21, 9, 0, tzinfo=timezone.utc)


def campaign_eligible(code: str, tier_id: str, country_code: str, at: datetime) -> list[str]:
    """Return the reasons a campaign is NOT eligible (empty list = eligible)."""
    c = CAMPAIGNS.get(code)
    if not c:
        return ["unknown_code"]
    reasons = []
    if tier_id not in c["tiers"]:
        reasons.append("tier_not_included")
    if c["countries"] and country_code not in c["countries"]:
        reasons.append("residence_not_eligible")
    if not (datetime.fromisoformat(c["valid_from"]) <= at <= datetime.fromisoformat(c["valid_to"])):
        reasons.append("outside_validity")
    return reasons


def server_price(tier_id: str, quantity: int, campaign_code: str | None) -> tuple[float, float]:
    """(base, discount) in USD. Campaign validity is checked by the caller."""
    base = TICKETS[tier_id]["price_usd"] * quantity
    disc = 0.0
    if campaign_code:
        c = CAMPAIGNS[campaign_code]
        if c["discount_percent"]:
            disc = round(base * c["discount_percent"] / 100, 2)
        elif c["discount_usd"]:
            disc = c["discount_usd"] * min(quantity, c["per_person"])
    return round(base, 2), round(disc, 2)
