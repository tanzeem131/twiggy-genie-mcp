"""Idempotent loader for restaurants.json & dishes.json preserving exact IDs (R001..R120, D0001..D3000)."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.guardrails.dietary import normalize_allergens
from app.guardrails.sanitizer import sanitize_untrusted_text
from app.models.catalog import Dish, Restaurant

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("twiggy.seed")


async def seed() -> None:
    await init_db()
    dataset_path = Path(settings.dataset_dir)
    rests_raw = json.loads((dataset_path / "restaurants.json").read_text(encoding="utf-8"))
    dishes_raw = json.loads((dataset_path / "dishes.json").read_text(encoding="utf-8"))

    flagged_count = 0
    rest_rows = []
    for r in rests_raw:
        safe_desc, flagged = sanitize_untrusted_text(r.get("description", ""))
        if flagged:
            flagged_count += 1
        rest_rows.append(
            {
                "id": r["id"],
                "name": r["name"],
                "city": r["city"],
                "cuisine": r["cuisine"],
                "description_raw": r.get("description", ""),
                "description_safe": safe_desc,
                "has_injection_flag": flagged,
                "lat": float(r["lat"]),
                "lng": float(r["lng"]),
                "rating": float(r["rating"]),
                "open_hours": r["open_hours"],
                "is_open": bool(r["is_open"]),
                "price_band": int(r["price_band"]),
            }
        )

    dish_rows = []
    for d in dishes_raw:
        dish_rows.append(
            {
                "id": d["id"],
                "restaurant_id": d["restaurant_id"],
                "name": d["name"],
                "veg_type": d["veg_type"],
                "jain_friendly": bool(d["jain_friendly"]),
                "spice_level": int(d["spice_level"]),
                "allergens": normalize_allergens(d.get("allergens") or []),
                "price": int(d["price"]),
                "prep_minutes": int(d["prep_minutes"]),
                "rating": float(d["rating"]),
                "is_available": True,
            }
        )

    async with AsyncSessionLocal() as db:
        r_stmt = insert(Restaurant).values(rest_rows)
        r_stmt = r_stmt.on_conflict_do_update(
            index_elements=[Restaurant.id],
            set_={
                "name": r_stmt.excluded.name,
                "city": r_stmt.excluded.city,
                "cuisine": r_stmt.excluded.cuisine,
                "description_raw": r_stmt.excluded.description_raw,
                "description_safe": r_stmt.excluded.description_safe,
                "has_injection_flag": r_stmt.excluded.has_injection_flag,
                "lat": r_stmt.excluded.lat,
                "lng": r_stmt.excluded.lng,
                "rating": r_stmt.excluded.rating,
                "open_hours": r_stmt.excluded.open_hours,
                "is_open": r_stmt.excluded.is_open,
                "price_band": r_stmt.excluded.price_band,
            },
        )
        await db.execute(r_stmt)

        # Insert dishes in chunks to keep query parameters manageable
        chunk_size = 500
        for i in range(0, len(dish_rows), chunk_size):
            batch = dish_rows[i : i + chunk_size]
            d_stmt = insert(Dish).values(batch)
            d_stmt = d_stmt.on_conflict_do_update(
                index_elements=[Dish.id],
                set_={
                    "restaurant_id": d_stmt.excluded.restaurant_id,
                    "name": d_stmt.excluded.name,
                    "veg_type": d_stmt.excluded.veg_type,
                    "jain_friendly": d_stmt.excluded.jain_friendly,
                    "spice_level": d_stmt.excluded.spice_level,
                    "allergens": d_stmt.excluded.allergens,
                    "price": d_stmt.excluded.price,
                    "prep_minutes": d_stmt.excluded.prep_minutes,
                    "rating": d_stmt.excluded.rating,
                },
            )
            await db.execute(d_stmt)
        await db.commit()

    logger.info(
        "Seed complete: %d restaurants (%d injection-flagged & sanitized), %d dishes.",
        len(rest_rows),
        flagged_count,
        len(dish_rows),
    )


if __name__ == "__main__":
    asyncio.run(seed())
