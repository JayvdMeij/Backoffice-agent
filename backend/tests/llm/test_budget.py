import threading
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from draftline.core.llm.budget import Budget
from draftline.core.llm.errors import BudgetExceededError


def test_parallel_calls_never_hold_more_than_the_limit() -> None:
    budget = Budget(Decimal("1.00"))
    lock = threading.Lock()
    in_flight = highest = Decimal(0)

    def call(_: int) -> bool:
        nonlocal in_flight, highest
        try:
            with budget.reserve(Decimal("0.30")) as reservation:
                with lock:
                    in_flight += Decimal("0.30")
                    highest = max(highest, in_flight)
                time.sleep(0.002)
                with lock:
                    in_flight -= Decimal("0.30")
                reservation.settle(Decimal("0.05"))
        except BudgetExceededError:
            return False
        return True

    with ThreadPoolExecutor(8) as pool:
        done = sum(pool.map(call, range(40)))

    # After 15 calls $0.75 is spent, so a maximum of $0.30 no longer fits.
    assert done == 15
    assert budget.spent == Decimal("0.75")
    assert Decimal("0.30") < highest <= Decimal("0.90")


def test_a_call_waits_for_others_instead_of_failing() -> None:
    budget = Budget(Decimal("0.30"))
    started = threading.Event()

    def slow() -> None:
        with budget.reserve(Decimal("0.30")) as reservation:
            started.set()
            time.sleep(0.02)
            reservation.settle(Decimal(0))

    thread = threading.Thread(target=slow)
    thread.start()
    started.wait(timeout=5)
    with budget.reserve(Decimal("0.30")) as reservation:
        reservation.settle(Decimal("0.10"))
    thread.join(timeout=5)

    assert budget.spent == Decimal("0.10")


def test_a_call_that_crashes_is_booked_at_its_maximum() -> None:
    budget = Budget(Decimal("1"))

    with pytest.raises(RuntimeError), budget.reserve(Decimal("0.40")):
        raise RuntimeError

    assert budget.spent == Decimal("0.40")
