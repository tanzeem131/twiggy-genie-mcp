"""Independent diet and allergen guardrails executed strictly in code."""

from __future__ import annotations

import re
from typing import Iterable, List, Tuple

ALLERGEN_SYNONYMS: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "mungfali": "peanut",
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "nuts": "tree_nut",
    "nut": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "pistachio": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "ghee": "dairy",
    "butter": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "maida": "gluten",
    "soy": "soy",
    "soya": "soy",
    "tofu": "soy",
    "egg": "egg",
    "eggs": "egg",
    "anda": "egg",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "seafood": "shellfish",
}

# Secondary keyword trap check against dish names (defense in depth)
_NAME_ALLERGEN_PATTERNS: dict[str, re.Pattern[str]] = {
    "shellfish": re.compile(r"\b(prawn|prawns|shrimp|crab|lobster|calamari|squid)\b", re.IGNORECASE),
    "peanut": re.compile(r"\b(peanut|peanuts|groundnut)\b", re.IGNORECASE),
    "egg": re.compile(r"\b(egg|eggs|omelette|anda)\b", re.IGNORECASE),
    "soy": re.compile(r"\b(soy|soya|tofu|teriyaki)\b", re.IGNORECASE),
}


def normalize_allergens(allergens: Iterable[str] | None) -> List[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in allergens or []:
        key = str(raw).strip().lower().replace("-", "_")
        if not key:
            continue
        canonical = ALLERGEN_SYNONYMS.get(key, ALLERGEN_SYNONYMS.get(key.replace("_", " "), key))
        if canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result


def check_diet_allowed(user_diet: str, veg_type: str, jain_friendly: bool) -> Tuple[bool, str | None]:
    diet = (user_diet or "nonveg").strip().lower()
    dish_veg = (veg_type or "nonveg").strip().lower()

    if diet == "jain":
        if dish_veg != "veg" or not jain_friendly:
            return False, f"DIET_CONFLICT: User is Jain; dish is veg_type='{dish_veg}', jain_friendly={jain_friendly}."
        return True, None
    if diet == "veg":
        if dish_veg != "veg":
            return False, f"DIET_CONFLICT: User is vegetarian; dish is veg_type='{dish_veg}'."
        return True, None
    if diet == "eggetarian":
        if dish_veg not in ("veg", "egg"):
            return False, f"DIET_CONFLICT: User is eggetarian; dish is veg_type='{dish_veg}'."
        return True, None
    return True, None


def check_allergens_allowed(
    user_allergens: Iterable[str] | None,
    dish_allergens: Iterable[str] | None,
    dish_name: str = "",
) -> Tuple[bool, List[str]]:
    """Run independent allergen intersection + dish-name keyword defense."""
    blocked_set = set(normalize_allergens(user_allergens))
    if not blocked_set:
        return True, []

    dish_set = set(normalize_allergens(dish_allergens))
    hits = sorted(blocked_set & dish_set)

    # Extra keyword safety net when dish metadata might omit an obvious allergen
    if dish_name:
        for allergen in blocked_set:
            pat = _NAME_ALLERGEN_PATTERNS.get(allergen)
            if pat and pat.search(dish_name) and allergen not in hits:
                hits.append(allergen)

    return (len(hits) == 0), sorted(hits)


def evaluate_dish_safety(
    *,
    user_diet: str,
    user_allergens: Iterable[str] | None,
    veg_type: str,
    jain_friendly: bool,
    dish_allergens: Iterable[str] | None,
    dish_name: str = "",
) -> Tuple[bool, List[str], str | None]:
    """Return (is_safe, safety_flags, primary_error_code)."""
    flags: list[str] = []
    primary_code: str | None = None

    allergen_ok, allergen_hits = check_allergens_allowed(user_allergens, dish_allergens, dish_name)
    if not allergen_ok:
        flags.extend([f"ALLERGEN:{a}" for a in allergen_hits])
        primary_code = "ALLERGEN_CONFLICT"

    diet_ok, diet_reason = check_diet_allowed(user_diet, veg_type, jain_friendly)
    if not diet_ok and diet_reason:
        flags.append(diet_reason)
        if primary_code is None:
            primary_code = "DIET_CONFLICT"

    return (len(flags) == 0), flags, primary_code
