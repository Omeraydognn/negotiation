"""Time zone of a lead when the sandbox does not send one.

The 975 leads added to the real run on 29 Nov carry location.city/country but NO location.time_zone
(the original 25 did). Without a zone the contact-hours check was skipped and US leads were reached
at 2-5 am local time. Resolution order: lead.timezone -> city -> single-zone country -> None.
None means UNKNOWN: the orchestrator then does not initiate contact (better late than at night).
"""
from __future__ import annotations

import unicodedata

CITY_TZ = {
    # US (site's cities + common diaspora hubs)
    "new york": "America/New_York", "new york city": "America/New_York", "nyc": "America/New_York",
    "boston": "America/New_York", "washington": "America/New_York", "washington dc": "America/New_York",
    "washington, dc": "America/New_York", "miami": "America/New_York", "new jersey": "America/New_York",
    "philadelphia": "America/New_York", "atlanta": "America/New_York", "pittsburgh": "America/New_York",
    "baltimore": "America/New_York", "charlotte": "America/New_York", "orlando": "America/New_York",
    "detroit": "America/Detroit", "chicago": "America/Chicago", "houston": "America/Chicago",
    "austin": "America/Chicago", "dallas": "America/Chicago", "san antonio": "America/Chicago",
    "minneapolis": "America/Chicago", "denver": "America/Denver", "phoenix": "America/Phoenix",
    "salt lake city": "America/Denver", "los angeles": "America/Los_Angeles", "san francisco": "America/Los_Angeles",
    "san jose": "America/Los_Angeles", "seattle": "America/Los_Angeles", "san diego": "America/Los_Angeles",
    "portland": "America/Los_Angeles", "palo alto": "America/Los_Angeles", "las vegas": "America/Los_Angeles",
    # Canada
    "toronto": "America/Toronto", "montreal": "America/Toronto", "ottawa": "America/Toronto",
    "vancouver": "America/Vancouver", "calgary": "America/Edmonton",
    # Europe / UK
    "london": "Europe/London", "manchester": "Europe/London", "berlin": "Europe/Berlin", "munich": "Europe/Berlin",
    "münchen": "Europe/Berlin", "hamburg": "Europe/Berlin", "frankfurt": "Europe/Berlin", "cologne": "Europe/Berlin",
    "köln": "Europe/Berlin", "stuttgart": "Europe/Berlin", "düsseldorf": "Europe/Berlin",
    "amsterdam": "Europe/Amsterdam", "rotterdam": "Europe/Amsterdam", "the hague": "Europe/Amsterdam",
    "eindhoven": "Europe/Amsterdam", "paris": "Europe/Paris", "lyon": "Europe/Paris", "zurich": "Europe/Zurich",
    "zürich": "Europe/Zurich", "geneva": "Europe/Zurich", "stockholm": "Europe/Stockholm", "vienna": "Europe/Vienna",
    "wien": "Europe/Vienna", "brussels": "Europe/Brussels", "antwerp": "Europe/Brussels",
    "copenhagen": "Europe/Copenhagen", "oslo": "Europe/Oslo", "helsinki": "Europe/Helsinki", "dublin": "Europe/Dublin",
    "madrid": "Europe/Madrid", "barcelona": "Europe/Madrid", "milan": "Europe/Rome", "rome": "Europe/Rome",
    "lisbon": "Europe/Lisbon", "warsaw": "Europe/Warsaw", "prague": "Europe/Prague",
    # Other
    "dubai": "Asia/Dubai", "abu dhabi": "Asia/Dubai", "doha": "Asia/Qatar", "riyadh": "Asia/Riyadh",
    "singapore": "Asia/Singapore", "sydney": "Australia/Sydney", "melbourne": "Australia/Melbourne",
    "brisbane": "Australia/Brisbane", "perth": "Australia/Perth", "tokyo": "Asia/Tokyo", "hong kong": "Asia/Hong_Kong",
    "tel aviv": "Asia/Jerusalem", "baku": "Asia/Baku", "london uk": "Europe/London",
}

# Countries with a single time zone (multi-zone ones such as US, CA, AU, BR, RU need the city).
COUNTRY_TZ = {
    "GB": "Europe/London", "UK": "Europe/London", "IE": "Europe/Dublin", "DE": "Europe/Berlin",
    "NL": "Europe/Amsterdam", "FR": "Europe/Paris", "CH": "Europe/Zurich", "SE": "Europe/Stockholm",
    "AT": "Europe/Vienna", "BE": "Europe/Brussels", "DK": "Europe/Copenhagen", "NO": "Europe/Oslo",
    "FI": "Europe/Helsinki", "IT": "Europe/Rome", "ES": "Europe/Madrid", "PL": "Europe/Warsaw",
    "CZ": "Europe/Prague", "PT": "Europe/Lisbon", "LU": "Europe/Luxembourg", "AE": "Asia/Dubai",
    "QA": "Asia/Qatar", "SA": "Asia/Riyadh", "SG": "Asia/Singapore", "JP": "Asia/Tokyo", "IL": "Asia/Jerusalem",
    "AZ": "Asia/Baku", "TR": "Europe/Istanbul", "HK": "Asia/Hong_Kong",
}


def _norm(s: str | None) -> str:
    s = unicodedata.normalize("NFC", (s or "").strip().lower())
    return s.replace(".", "").replace("  ", " ")


def resolve_timezone(timezone: str | None, city: str | None, country: str | None) -> str | None:
    if timezone:
        return timezone
    c = _norm(city)
    if c in CITY_TZ:
        return CITY_TZ[c]
    first = c.split(",")[0].strip()
    if first in CITY_TZ:
        return CITY_TZ[first]
    return COUNTRY_TZ.get((country or "").strip().upper())
