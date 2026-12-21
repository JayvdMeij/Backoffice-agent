"""A cost limit that also holds when calls run at the same time. See ADR 0008."""

from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from threading import Condition

from draftline.core.llm.errors import BudgetExceededError


class Reservation:
    """The part of a budget one call may use."""

    def __init__(self, maximum: Decimal) -> None:
        self.maximum = maximum
        self.actual: Decimal | None = None

    def settle(self, actual: Decimal) -> None:
        """Book the real cost once it is known."""
        self.actual = actual


class Budget:
    """Reserve the maximum before a call, book the real cost after it."""

    def __init__(self, limit_usd: Decimal) -> None:
        self.limit = limit_usd
        self._spent = Decimal(0)
        self._reserved = Decimal(0)
        self._changed = Condition()

    @property
    def spent(self) -> Decimal:
        """Cost booked so far."""
        with self._changed:
            return self._spent

    @contextmanager
    def reserve(self, maximum: Decimal) -> Iterator[Reservation]:
        """Hold ``maximum`` during a call.

        Waits while other calls hold a reservation, because most turn out cheaper.
        A call that never settles is booked at its maximum: we do not know its cost.
        """
        with self._changed:
            while self._spent + self._reserved + maximum > self.limit:
                if self._reserved == 0:
                    left = self.limit - self._spent
                    raise BudgetExceededError(
                        f"the call can cost ${maximum:.4f}, but only ${left:.4f} of the "
                        f"${self.limit:.2f} budget is left"
                    )
                self._changed.wait()
            self._reserved += maximum
        reservation = Reservation(maximum)
        try:
            yield reservation
        finally:
            with self._changed:
                self._reserved -= maximum
                self._spent += maximum if reservation.actual is None else reservation.actual
                self._changed.notify_all()
