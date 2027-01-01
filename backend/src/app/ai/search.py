"""Menu search: words, meaning, and hard filters.

Words: trigram similarity over the English, Hindi and romanised names, so "panir tika" still
finds paneer tikka. Meaning: distance between vectors, for "something sweet". The two
rankings are merged by position (reciprocal rank fusion), because their scores cannot be
compared. Filters are exact and always read the live row.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import Select, and_, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embed import Embedder
from app.db import Database
from app.models import MenuCategory, MenuEmbedding, MenuItem

log = logging.getLogger("app.ai.search")
Mode = Literal["words", "meaning", "both"]
K = 60  # the usual constant for rank fusion
POOL = 30
# Below this a word match is noise. Measured in docs/EVALS.md.
MIN_WORDS = 0.35


@dataclass(frozen=True)
class Filters:
    diet: Literal["veg", "vegan", "egg", "non_veg"] | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    max_price_paise: int | None = None
    category: str | None = None


_NAMES = func.lower(func.concat_ws(" ", MenuItem.name_en, MenuItem.name_roman, MenuItem.name_hi))
_MORE = func.lower(
    func.concat_ws(
        " ",
        MenuItem.description_en,
        MenuItem.description_hi,
        MenuCategory.name_en,
        MenuCategory.name_hi,
    )
)


def _on_sale(tenant_id: uuid.UUID, filters: Filters) -> Any:
    rules = [
        MenuItem.tenant_id == tenant_id,
        ~MenuItem.archived,
        MenuItem.in_stock,
        or_(MenuItem.stock_count.is_(None), MenuItem.stock_count > 0),
    ]
    if filters.diet:
        # Vegan food is vegetarian too; an egg eater also eats what has no egg.
        allowed = {
            "vegan": ["vegan"],
            "veg": ["veg", "vegan"],
            "egg": ["veg", "vegan", "egg"],
            "non_veg": ["non_veg"],
        }[filters.diet]
        rules.append(MenuItem.diet.in_(allowed))
    if filters.min_spice is not None:
        rules.append(MenuItem.spice >= filters.min_spice)
    if filters.max_spice is not None:
        rules.append(MenuItem.spice <= filters.max_spice)
    if filters.max_price_paise is not None:
        rules.append(MenuItem.price_paise <= filters.max_price_paise)
    if filters.category:
        name = filters.category.lower()
        rules.append(
            or_(
                func.word_similarity(name, func.lower(MenuCategory.name_en)) >= 0.5,
                func.word_similarity(name, func.lower(MenuCategory.name_hi)) >= 0.5,
            )
        )
    return and_(*rules)


def _from() -> Select[uuid.UUID]:
    return select(MenuItem.id).join(
        MenuCategory,
        and_(MenuCategory.tenant_id == MenuItem.tenant_id, MenuCategory.id == MenuItem.category_id),
    )


async def find(
    db: AsyncSession,
    embedder: Embedder | None,
    tenant_id: uuid.UUID,
    query: str,
    filters: Filters | None = None,
    *,
    limit: int = 8,
    mode: Mode = "both",
    vector: list[float] | None = None,
) -> list[uuid.UUID]:
    """Dish IDs, best first. With no query: what passes the filters, in menu order."""
    allowed = _on_sale(tenant_id, filters or Filters())
    query = " ".join(query.lower().split())[:200]
    if not query:
        rows = await db.scalars(
            _from().where(allowed).order_by(MenuCategory.position, MenuItem.position).limit(limit)
        )
        return list(rows)
    rankings: list[list[uuid.UUID]] = []
    if mode != "meaning":
        # The best single word counts most, so a filler word does not sink a good match.
        words = [w for w in query.split() if len(w) > 1] or [query]
        scores = [func.word_similarity(w, _NAMES) for w in words]
        in_names = sum(scores[1:], scores[0]) / literal(float(len(scores)))
        best = func.greatest(*scores) if len(scores) > 1 else scores[0]
        elsewhere = [func.word_similarity(w, _MORE) for w in words]
        more = func.greatest(*elsewhere) if len(elsewhere) > 1 else elsewhere[0]
        score = best * 0.6 + in_names * 0.4 + more * 0.2
        rows = await db.scalars(
            _from()
            .where(allowed, or_(best >= MIN_WORDS + 0.15, more >= 0.7))
            .order_by(score.desc(), MenuItem.position, MenuItem.id)
            .limit(POOL)
        )
        rankings.append(list(rows))
    if mode != "words" and embedder is not None:
        vector = vector or await embedder.query(query)
        rows = await db.scalars(
            _from()
            .join(
                MenuEmbedding,
                and_(
                    MenuEmbedding.tenant_id == MenuItem.tenant_id,
                    MenuEmbedding.menu_item_id == MenuItem.id,
                    MenuEmbedding.model == embedder.name,
                ),
            )
            .where(allowed)
            .order_by(MenuEmbedding.vector.cosine_distance(vector), MenuItem.id)
            .limit(POOL)
        )
        rankings.append(list(rows))
    merged: dict[uuid.UUID, float] = {}
    for ranking in rankings:
        for position, item_id in enumerate(ranking):
            merged[item_id] = merged.get(item_id, 0) + 1 / (K + position + 1)
    return sorted(merged, key=lambda i: -merged[i])[:limit]


def _text(item: MenuItem, category: MenuCategory) -> str:
    spice = ("not spicy", "mild", "spicy, teekha", "very spicy, bahut teekha")[item.spice]
    diet = {
        "veg": "vegetarian",
        "vegan": "vegan, vegetarian",
        "egg": "contains egg",
        "non_veg": "non-vegetarian",
    }[item.diet]
    parts = (
        item.name_en,
        item.name_hi,
        item.name_roman,
        item.description_en,
        item.description_hi,
        category.name_en,
        category.name_hi,
        spice,
        diet,
    )
    return ". ".join(p for p in parts if p)


async def refresh(db: Database, embedder: Embedder, tenant_id: uuid.UUID) -> int:
    """Make the vectors that are missing, or that belong to an older text or model."""
    async with db.tenant_tx(tenant_id) as s:
        rows = (
            await s.execute(
                select(MenuItem, MenuCategory, MenuEmbedding.text_hash, MenuEmbedding.model)
                .join(MenuCategory, MenuCategory.id == MenuItem.category_id)
                .outerjoin(
                    MenuEmbedding,
                    and_(
                        MenuEmbedding.tenant_id == MenuItem.tenant_id,
                        MenuEmbedding.menu_item_id == MenuItem.id,
                    ),
                )
                .where(MenuItem.tenant_id == tenant_id, ~MenuItem.archived)
            )
        ).all()
    stale = []
    for item, category, old_hash, old_model in rows:
        content = _text(item, category)
        digest = hashlib.sha256(content.encode()).digest()
        if (old_hash, old_model) != (digest, embedder.name):
            stale.append((item.id, content, digest))
    if not stale:
        return 0
    vectors = await embedder.passages([content for _, content, _ in stale])
    async with db.tenant_tx(tenant_id) as s:
        for (item_id, _, digest), vector in zip(stale, vectors, strict=True):
            values = {
                "model": embedder.name,
                "size": embedder.size,
                "text_hash": digest,
                "vector": vector,
            }
            await s.execute(
                pg_insert(MenuEmbedding)
                .values(tenant_id=tenant_id, menu_item_id=item_id, **values)
                .on_conflict_do_update(index_elements=["tenant_id", "menu_item_id"], set_=values)
            )
    log.info("search vectors made", extra={"count": len(stale)})
    return len(stale)
