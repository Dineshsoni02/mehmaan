"""The vectors behind the search by meaning. The real model is measured in docs/EVALS.md; here
a stand-in turns words into numbers, so that the code around it can be tested."""

from __future__ import annotations

from app.ai.search import find, refresh
from app.config import Settings
from app.db import Database
from test_tenancy import MakeRestaurant


class Letters:
    name = "letters"
    size = 26

    async def query(self, text: str) -> list[float]:
        return [text.lower().count(chr(97 + i)) + 0.01 for i in range(self.size)]

    async def passages(self, texts: list[str]) -> list[list[float]]:
        return [await self.query(t) for t in texts]


async def test_vectors_are_made_once_for_one_restaurant_and_again_when_a_dish_changes(
    make_restaurant: MakeRestaurant, settings: Settings
) -> None:
    a, b = await make_restaurant(), await make_restaurant()
    db, letters = Database(settings), Letters()
    try:
        assert await refresh(db, letters, a.tenant_id) == len(a.items)
        assert await refresh(db, letters, a.tenant_id) == 0
        assert b.sql("SELECT count(*) FROM menu_embeddings") == [(0,)], "only of this one"
        assert await refresh(db, letters, b.tenant_id) == len(b.items)

        kulfi = a.items["Kulfi"]
        a.sql("UPDATE menu_items SET description_en = 'Zzz zzz zzz zzz' WHERE id = :i", i=kulfi)
        assert await refresh(db, letters, a.tenant_id) == 1
        for r in (a, b):
            async with db.tenant_tx(r.tenant_id) as s:
                found = await find(s, letters, r.tenant_id, "zzz", mode="meaning")
            assert found
            assert set(found) <= set(r.items.values()), "only dishes of this restaurant"
            assert (found[0] == kulfi) is (r is a)

        # A new model makes all of them again, also for text that did not change.
        letters.name = "letters-2"
        assert await refresh(db, letters, a.tenant_id) == len(a.items)
    finally:
        await db.close()
