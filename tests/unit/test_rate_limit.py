from concurrent.futures import ThreadPoolExecutor

from tankobox.application.auth import RateLimiter


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def fail(limiter: RateLimiter, key: str, times: int) -> None:
    for _ in range(times):
        assert limiter.acquire(key) is None


def test_the_fifth_failure_blocks_for_fifteen_minutes() -> None:
    clock = Clock()
    limiter = RateLimiter(clock=clock)
    fail(limiter, "a", 4)
    clock.now += 600
    fail(limiter, "a", 1)

    assert limiter.acquire("a") == 900
    clock.now += 899
    assert limiter.acquire("a") == 1
    clock.now += 1
    fail(limiter, "a", 5)


def test_failures_older_than_the_window_are_forgotten() -> None:
    clock = Clock()
    limiter = RateLimiter(clock=clock)
    fail(limiter, "a", 4)
    clock.now += 901

    fail(limiter, "a", 5)

    assert limiter.acquire("a") is not None


def test_a_refunded_attempt_does_not_count() -> None:
    limiter = RateLimiter(clock=Clock())
    fail(limiter, "a", 4)
    for _ in range(3):
        assert limiter.acquire("a") is None
        limiter.refund("a")
    fail(limiter, "a", 1)

    assert limiter.acquire("a") is not None


def test_memory_is_bounded_and_blocks_outlast_a_flood() -> None:
    limiter = RateLimiter(clock=Clock(), max_keys=10)
    fail(limiter, "blocked", 5)

    for number in range(100):
        limiter.acquire(f"other {number}")

    assert len(limiter) == 10
    assert limiter.acquire("blocked") is not None


def test_a_table_full_of_blocks_still_takes_a_new_key() -> None:
    limiter = RateLimiter(clock=Clock(), max_keys=2)
    fail(limiter, "a", 5)
    fail(limiter, "b", 5)

    assert limiter.acquire("c") is None
    assert len(limiter) == 2


def test_threads_cannot_pass_the_limit() -> None:
    limiter = RateLimiter(clock=Clock())

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(limiter.acquire, ["a"] * 200))

    assert results.count(None) == 5


def test_a_refunded_block_leaves_nothing_behind() -> None:
    limiter = RateLimiter(clock=Clock())
    fail(limiter, "a", 5)
    assert limiter.newly_blocked("a")

    for _ in range(5):
        limiter.refund("a")

    assert len(limiter) == 0
    # Read directly: nothing public shows what is remembered about a key that is gone.
    assert limiter._reported == {}


def test_a_blocked_key_that_is_evicted_leaves_nothing_behind() -> None:
    limiter = RateLimiter(clock=Clock(), max_keys=1)
    fail(limiter, "a", 5)
    assert limiter.newly_blocked("a")

    fail(limiter, "b", 1)

    assert limiter._reported == {}
