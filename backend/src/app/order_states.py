"""The life of an order. This table is the only place that says what may happen and who
may do it; everything else asks here."""

from __future__ import annotations

from enum import StrEnum


class State(StrEnum):
    AWAITING = "awaiting_staff"
    ACCEPTED = "accepted"
    PREPARING = "preparing"
    READY = "ready"
    SERVED = "served"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class Actor(StrEnum):
    DINER = "diner"
    STAFF = "staff"
    SYSTEM = "system"


ALLOWED: dict[tuple[State, State], frozenset[Actor]] = {
    (State.AWAITING, State.ACCEPTED): frozenset({Actor.STAFF}),
    (State.AWAITING, State.REJECTED): frozenset({Actor.STAFF, Actor.SYSTEM}),
    (State.AWAITING, State.CANCELLED): frozenset({Actor.DINER}),
    (State.ACCEPTED, State.PREPARING): frozenset({Actor.STAFF}),
    (State.PREPARING, State.READY): frozenset({Actor.STAFF}),
    (State.READY, State.SERVED): frozenset({Actor.STAFF}),
    (State.ACCEPTED, State.CANCELLED): frozenset({Actor.STAFF}),
    (State.PREPARING, State.CANCELLED): frozenset({Actor.STAFF}),
}

# Still on someone's to-do list.
ACTIVE = (State.AWAITING, State.ACCEPTED, State.PREPARING, State.READY)

# Why an order was closed. Kept on the order, so "timed out" and "rejected by staff" are
# one state with two different messages.
TIMED_OUT = "timed_out"
DINER_CANCELLED = "diner_cancelled"
REASONS: dict[State, frozenset[str]] = {
    State.REJECTED: frozenset({"kitchen_busy", "item_unavailable", "not_at_table", "other"}),
    State.CANCELLED: frozenset({"diner_asked", "item_unavailable", "mistake", "other"}),
}


def allowed(before: State, after: State, actor: Actor) -> bool:
    return actor in ALLOWED.get((before, after), frozenset())


def food_untouched(before: State) -> bool:
    """Counted portions go back on sale only if nobody has started cooking."""
    return before in (State.AWAITING, State.ACCEPTED)
