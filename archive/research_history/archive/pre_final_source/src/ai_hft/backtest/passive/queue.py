"""Replay a single post-only order behind displayed Nasdaq orders at one price."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

NS_MS = 1_000_000
PRICE_SCALE = 1_000_000_000
BAD_DATA = 4 | 8
SNAPSHOT = 32


class UnreliableBook(ValueError):
    """The replay cannot establish an auditable displayed book."""


@dataclass(frozen=True)
class Event:
    action: str
    side: str
    price: int
    size: int
    order_id: int
    flags: int = 0
    sequence: int | None = None
    event_ns: int | None = None
    receive_ns: int | None = None


@dataclass(frozen=True)
class Batch:
    available_ns: int
    events: tuple[Event, ...]


@dataclass(frozen=True)
class Request:
    decision_ns: int
    side: str
    limit: int
    shares: int
    latency_ms: int = 100
    cancel_latency_ms: int = 100
    rest_ms: int = 3_000


@dataclass(frozen=True)
class Fill:
    time_ns: int
    shares: int
    price: int
    reference_mid: float


@dataclass(frozen=True)
class Entry:
    status: str
    arrival_ns: int
    done_ns: int
    ahead_at_arrival: int
    fills: tuple[Fill, ...]
    risk_trigger: str | None = None


class Book:
    """Resting order quantities; execution reductions arrive as separate cancels."""

    def __init__(self) -> None:
        self.orders: dict[int, tuple[str, int, int]] = {}
        self.depth: dict[str, dict[int, int]] = {"B": {}, "A": {}}

    def copy(self) -> "Book":
        result = Book()
        result.orders = self.orders.copy()
        result.depth = {side: levels.copy() for side, levels in self.depth.items()}
        return result

    def bbo(self) -> tuple[int, int] | None:
        bid, ask = self.depth["B"], self.depth["A"]
        return (max(bid), min(ask)) if bid and ask else None

    def apply(self, event: Event) -> None:
        if event.action == "A":
            if (
                event.order_id in self.orders
                or event.order_id <= 0
                or event.side not in self.depth
                or not 0 < event.price < 2**63 - 1
                or event.size <= 0
            ):
                raise UnreliableBook("Invalid Nasdaq add.")
            self.orders[event.order_id] = (event.side, event.price, event.size)
            levels = self.depth[event.side]
            levels[event.price] = levels.get(event.price, 0) + event.size
        elif event.action == "C":
            old = self.orders.get(event.order_id)
            if old is None or not 0 < event.size <= old[2]:
                raise UnreliableBook("Cancellation without matching displayed quantity.")
            side, price, size = old
            levels = self.depth[side]
            levels[price] -= event.size
            if levels[price] == 0:
                del levels[price]
            if size == event.size:
                del self.orders[event.order_id]
            else:
                self.orders[event.order_id] = (side, price, size - event.size)
        elif event.action == "R":
            self.orders.clear()
            self.depth = {"B": {}, "A": {}}
        elif event.action not in {"F", "T", "N"}:
            raise UnreliableBook(f"Unexpected Nasdaq action {event.action!r}.")


def replay_entry(
    batches: Iterable[Batch],
    request: Request,
    *,
    verified_start: bool,
    initial_book: Book | None = None,
    marks: Iterable[tuple[int, float]] = (),
    stop_bps: float = 20.0,
    target_bps: float = 30.0,
) -> Entry:
    """Join the displayed tail and count eligible execution records during order life."""
    if not verified_start:
        raise UnreliableBook("Replay requires a verified initial book or complete session feed.")
    if (
        request.side not in {"B", "A"}
        or request.limit <= 0
        or request.shares <= 0
        or min(request.latency_ms, request.cancel_latency_ms) < 0
        or request.rest_ms <= 0
    ):
        raise ValueError("Invalid passive order parameters.")
    arrival = request.decision_ns + request.latency_ms * NS_MS
    deadline = arrival + (request.rest_ms + request.cancel_latency_ms) * NS_MS
    book = initial_book.copy() if initial_book is not None else Book()
    ahead: set[int] | None = None
    initial_depth = 0
    fills: list[Fill] = []
    remaining = request.shares
    last_time = -1
    risk_trigger = None
    direction = 1 if request.side == "B" else -1
    marks = iter(marks)
    mark = next(marks, None)
    for batch in batches:
        now = batch.available_ns
        if now < last_time:
            raise UnreliableBook("Nonmonotonic queue replay.")
        last_time = now
        while mark is not None and mark[0] < now and mark[0] <= deadline:
            when, midpoint = mark
            if fills and when >= fills[0].time_ns and risk_trigger is None:
                move = direction * (midpoint / fills[0].reference_mid - 1) * 10_000
                if move <= -stop_bps or move >= target_bps:
                    risk_trigger = "stop" if move <= -stop_bps else "target"
                    deadline = min(deadline, when + request.cancel_latency_ms * NS_MS)
            mark = next(marks, None)
        if now > arrival and ahead is None:
            bbo = book.bbo()
            if bbo is None or bbo[0] >= bbo[1] or request.limit != bbo[0 if direction > 0 else 1]:
                return Entry("post_only_rejected", arrival, arrival, 0, ())
            ahead = {
                oid
                for oid, (side, price, _) in book.orders.items()
                if side == request.side and price == request.limit
            }
            initial_depth = sum(book.orders[oid][2] for oid in ahead)
        if now > deadline:
            return Entry(
                "partial" if fills else "expired",
                arrival,
                deadline,
                initial_depth,
                tuple(fills),
                risk_trigger,
            )
        # Validate the atomic message before crediting any execution.
        for event in batch.events:
            if event.flags & BAD_DATA and not (
                event.flags & SNAPSHOT and now < arrival and not event.flags & 4
            ):
                raise UnreliableBook("Gap or unreliable capture time.")
            if (event.action == "R" or event.flags & SNAPSHOT) and now >= arrival:
                raise UnreliableBook("Book reset while passive order may be live.")
        for event in batch.events:
            if event.action == "F":
                resting = book.orders.get(event.order_id)
                if resting is None or not 0 < event.size <= resting[2]:
                    raise UnreliableBook("Execution without matching displayed order.")
                bbo = book.bbo() if ahead is not None and not ahead and remaining else None
                if (
                    bbo is not None
                    and bbo[0 if direction > 0 else 1] == request.limit
                    and bbo[0] < bbo[1]
                    and resting[:2] == (request.side, request.limit)
                    and event.price == request.limit
                ):
                    shares = min(remaining, event.size)
                    fills.append(Fill(now, shares, request.limit, sum(bbo) / (2 * PRICE_SCALE)))
                    remaining -= shares
            book.apply(event)
            if ahead is not None and event.action == "C" and event.order_id not in book.orders:
                ahead.discard(event.order_id)
        if remaining == 0:
            return Entry("filled", arrival, now, initial_depth, tuple(fills), risk_trigger)
        if ahead is not None:
            opposing = book.depth["A" if direction > 0 else "B"]
            if opposing and (
                min(opposing) <= request.limit if direction > 0 else max(opposing) >= request.limit
            ):
                return Entry(
                    "ambiguous_cross", arrival, now, initial_depth, tuple(fills), risk_trigger
                )
    raise UnreliableBook("Feed ended before the order resolved.")
