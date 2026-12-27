"""Dataset-grounded canonical query normalizer for Twiggy Genie.

All canonical target terms strictly match vocabulary present in `twiggy_genie_v1`:
  - 6 cities: Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, Pune
  - 8 cuisines: Biryani, Chinese, Desserts, Healthy, North Indian, Seafood, South Indian, Street Food
  - 46 unique base dishes (chicken, paneer, biryani, masala, dosa, idli, sambar, vada, etc.)
  - 25 restaurant name tokens (dosa, express, point, junction, kitchen, cafe, tadka, sweet, etc.)

Arbitrary spelling typos beyond these common aliases/Hinglish terms are handled automatically
by PostgreSQL `pg_trgm` trigram similarity in `services/catalog.py`.
"""

from __future__ import annotations

import re
from typing import Optional

CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "banglore": "Bengaluru",
    "bengalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "bom": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "ncr": "Delhi",
    "del": "Delhi",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "hyderabd": "Hyderabad",
    "pune": "Pune",
    "poona": "Pune",
    "pnq": "Pune",
    "chennai": "Chennai",
    "madras": "Chennai",
    "maa": "Chennai",
}

CUISINE_ALIASES: dict[str, str] = {
    "biryani": "Biryani",
    "biriyani": "Biryani",
    "briyani": "Biryani",
    "biryni": "Biryani",
    "chinese": "Chinese",
    "indo chinese": "Chinese",
    "indochinese": "Chinese",
    "chinise": "Chinese",
    "desserts": "Desserts",
    "dessert": "Desserts",
    "sweet": "Desserts",
    "sweets": "Desserts",
    "mithai": "Desserts",
    "deserts": "Desserts",
    "healthy": "Healthy",
    "diet": "Healthy",
    "fit": "Healthy",
    "north indian": "North Indian",
    "north": "North Indian",
    "punjabi": "North Indian",
    "seafood": "Seafood",
    "sea food": "Seafood",
    "coastal": "Seafood",
    "south indian": "South Indian",
    "south": "South Indian",
    "udupi": "South Indian",
    "street food": "Street Food",
    "street": "Street Food",
    "chaat": "Street Food",
    "chat": "Street Food",
}

# Multi-word phrase replacements (applied before single-token lookup)
_PHRASE_SYNONYMS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(gol\s*gappa|golgappe|puchka|fuchka)\b", re.IGNORECASE), "pani puri"),
    (re.compile(r"\bgulab\s*jamun\b|\bgulabjamun\b|\bgulab\s*jmn\b", re.IGNORECASE), "gulab jamun"),
    (re.compile(r"\bras\s*malai\b", re.IGNORECASE), "rasmalai"),
    (re.compile(r"\bcottage\s+cheese\b", re.IGNORECASE), "paneer"),
    (re.compile(r"\bchole\s+bhatura\b|\bchhole\s+bhature\b", re.IGNORECASE), "chole bhature"),
    (re.compile(r"\bidli\s+sambhar\b|\bidly\s+sambhar\b", re.IGNORECASE), "idli sambar"),
    (re.compile(r"\bmedu\s+wada\b", re.IGNORECASE), "medu vada"),
    (re.compile(r"\bwada\s+paav\b|\bvada\s+paav\b", re.IGNORECASE), "vada pav"),
    (re.compile(r"\bpav\s+bhajji\b|\bpaav\s+bhaji\b", re.IGNORECASE), "pav bhaji"),
    (re.compile(r"\bveg\s+hakka\s+noodle\b", re.IGNORECASE), "veg hakka noodles"),
    (re.compile(r"\bfruit\s+custrd\b", re.IGNORECASE), "fruit custard"),
]

# Single-token canonical map strictly targeting dataset tokens
TOKEN_SYNONYMS: dict[str, str] = {
    # Biryani
    "biriyani": "biryani",
    "biryni": "biryani",
    "briyani": "biryani",
    "bryani": "biryani",
    "birani": "biryani",
    "biryanis": "biryani",
    "biriyanis": "biryani",
    # Paneer
    "panr": "paneer",
    "pneer": "paneer",
    "paner": "paneer",
    "panner": "paneer",
    "panir": "paneer",
    # Chicken / Mutton / Egg / Seafood
    "chkn": "chicken",
    "chiken": "chicken",
    "chikn": "chicken",
    "chckn": "chicken",
    "murgh": "chicken",
    "mutn": "mutton",
    "muton": "mutton",
    "gosht": "mutton",
    "anda": "egg",
    "eggs": "egg",
    "prawns": "prawn",
    "prwn": "prawn",
    "shrimp": "prawn",
    "jhinga": "prawn",
    "crabs": "crab",
    # South Indian
    "dossa": "dosa",
    "dosaa": "dosa",
    "dosai": "dosa",
    "dosas": "dosa",
    "idly": "idli",
    "idlis": "idli",
    "sambhar": "sambar",
    "wada": "vada",
    "vadas": "vada",
    "mysur": "mysore",
    "masla": "masala",
    "msala": "masala",
    # North Indian / Street Food
    "alu": "aloo",
    "potato": "aloo",
    "parota": "paratha",
    "parotta": "paratha",
    "pratha": "paratha",
    "parathas": "paratha",
    "chhole": "chole",
    "chana": "chole",
    "bhatura": "bhature",
    "daal": "dal",
    "makhni": "makhani",
    "karahi": "kadai",
    "kadhahi": "kadai",
    "paav": "pav",
    "bhel": "bhel",
    "puris": "puri",
    "bhajji": "bhaji",
    "kati": "kathi",
    "rolls": "roll",
    "chawal": "rice",
    "khichri": "khichdi",
    "khichadi": "khichdi",
    # Chinese
    "schezuan": "schezwan",
    "szechuan": "schezwan",
    "shezwan": "schezwan",
    "noodle": "noodles",
    "chowmein": "noodles",
    "manchurin": "manchurian",
    "manchuriyan": "manchurian",
    "chili": "chilli",
    # Desserts / Healthy
    "browni": "brownie",
    "brownies": "brownie",
    "choc": "chocolate",
    "choco": "chocolate",
    "mungfali": "peanut",
    "groundnut": "peanut",
    "peanuts": "peanut",
    "salads": "salad",
    "qunoa": "quinoa",
    "sprout": "sprouts",
    "chat": "chaat",
    # Restaurant tokens
    "rest": "restaurant",
    "exprs": "express",
    "junc": "junction",
    "ktchn": "kitchen",
    "caffee": "cafe",
    "mithai": "sweet",
    "sweets": "sweet",
}


def normalize_city(city: Optional[str]) -> Optional[str]:
    if not city or not city.strip():
        return None
    raw = re.sub(r"\s+", " ", city.strip())
    return CITY_ALIASES.get(raw.lower(), raw)


def normalize_cuisine(cuisine: Optional[str]) -> Optional[str]:
    if not cuisine or not cuisine.strip():
        return None
    raw = re.sub(r"\s+", " ", cuisine.strip())
    return CUISINE_ALIASES.get(raw.lower(), raw)


def normalize_query(query: Optional[str]) -> str:
    """Canonicalize dataset dish/restaurant aliases without altering vague intent text or numbers."""
    text = re.sub(r"\s+", " ", (query or "").strip())
    if not text:
        return ""

    out = text
    for pattern, replacement in _PHRASE_SYNONYMS:
        out = pattern.sub(replacement, out)

    tokens = re.findall(r"[A-Za-z0-9]+", out)
    normalized_tokens: list[str] = []
    for tok in tokens:
        low = tok.lower()
        normalized_tokens.append(TOKEN_SYNONYMS.get(low, tok))
    return " ".join(normalized_tokens)
