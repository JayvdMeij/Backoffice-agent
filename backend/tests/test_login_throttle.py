from draftline.api.login import LoginThrottle


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_a_name_has_to_wait_after_too_many_failures() -> None:
    clock = Clock()
    throttle = LoginThrottle(attempts=3, seconds=60, clock=clock)
    for _ in range(3):
        assert not throttle.blocked("anna")
        throttle.failed("anna")

    assert throttle.blocked("anna")
    assert not throttle.blocked("bert")
    clock.now = 60
    assert not throttle.blocked("anna")


def test_getting_in_forgets_the_failures() -> None:
    throttle = LoginThrottle(attempts=2)
    throttle.failed("anna")
    throttle.succeeded("anna")
    throttle.failed("anna")

    assert not throttle.blocked("anna")


def test_the_memory_is_limited() -> None:
    throttle = LoginThrottle(attempts=1, max_names=2)
    for name in ("anna", "bert", "carl"):
        throttle.failed(name)

    assert [throttle.blocked(name) for name in ("anna", "bert", "carl")] == [False, True, True]
