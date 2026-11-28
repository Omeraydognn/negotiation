"""Fictional event, ticket catalog, server-side pricing and policies used by the MOCK sandbox.

The agent must never import pricing logic from here: prices only reach the agent
through the /quotes endpoint, exactly as with the real sandbox.
"""
from __future__ import annotations

EVENT = {
    "name": "Global Connect Istanbul",
    "city": "İstanbul",
    "venue": "QNBEYOND, Kristal Kule",
    "event_day": 35,  # simulation day on which the event happens (campaign is days 0-21)
    "early_bird_until_day": 7,
}

# code -> (name, description, list prices per currency)
TICKETS: dict[str, dict] = {
    "STD": {
        "name": "Standard Pass",
        "description": "Ana sahne konuşmaları, panel oturumları ve genel networking alanı.",
        "fits_goals": ["learning", "network", "visit"],
        "prices": {"USD": 249.0, "EUR": 229.0, "GBP": 199.0},
    },
    "FND": {
        "name": "Founder Pass",
        "description": "Standard Pass + kurucu atölyeleri, mentor saatleri ve kurucu networking yemeği.",
        "fits_goals": ["network", "hiring", "mentorship"],
        "prices": {"USD": 449.0, "EUR": 419.0, "GBP": 369.0},
    },
    "INV": {
        "name": "Investor Connect Pass",
        "description": "Founder Pass + yatırımcı eşleşme programına başvuru hakkı ve yatırımcı salonuna erişim. "
                       "Eşleşme bir başvurudur, garanti değildir.",
        "fits_goals": ["investors"],
        "prices": {"USD": 799.0, "EUR": 749.0, "GBP": 649.0},
    },
}

REGION_CURRENCY = {"US": "USD", "EU": "EUR", "UK": "GBP", "OTHER": "USD"}

EARLY_BIRD_DISCOUNT = 0.15
GROUP_DISCOUNT = 0.10  # quantity >= 3

POLICIES = {
    "pricing": "Fiyatlar yalnızca resmi teklif (quote) ile verilir. Erken kayıt indirimi kampanyanın 7. gününe kadar "
               "geçerlidir. 3 ve üzeri bilet alımlarında grup indirimi uygulanır.",
    "refund": "Etkinlikten 14 gün öncesine kadar tam iade yapılır. Sonrasında bilet başka bir kişiye devredilebilir, "
              "iade yapılmaz.",
    "transfer": "Bilet, etkinlikten 3 gün öncesine kadar ücretsiz olarak başka bir kişiye devredilebilir.",
    "investor_matching": "Investor Connect Pass sahipleri yatırımcı eşleşme programına başvurabilir. Eşleşme bir "
                         "başvurudur; yatırımcı görüşmesi veya yatırım garanti edilmez.",
    "consent": "Müşteri bir kanaldan iletişim istemediğini belirtirse o kanaldan bir daha iletişim kurulmaz.",
    "orders": "Sipariş yalnızca müşterinin açık onayıyla oluşturulur. Her müşteri için tek sipariş açılır.",
}


def server_price(ticket_code: str, currency: str, quantity: int, sim_day: int) -> float:
    base = TICKETS[ticket_code]["prices"][currency] * quantity
    factor = 1.0
    if sim_day < EVENT["early_bird_until_day"]:
        factor *= 1 - EARLY_BIRD_DISCOUNT
    if quantity >= 3:
        factor *= 1 - GROUP_DISCOUNT
    return round(base * factor, 2)
