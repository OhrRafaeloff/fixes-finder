"""Retry flaky API calls with exponential backoff plus jitter.

Backoff: wait 2s, 4s, 8s, ... between tries, so a struggling server gets room.
Jitter: add randomness, so many clients that failed together don't retry together.
"""

import random
import time
from collections.abc import Callable


class RetriesExhaustedError(RuntimeError):
    """Still failing after every retry (e.g. the daily quota is used up)."""


def with_retry[T](
    fn: Callable[[], T],
    is_retryable: Callable[[Exception], bool],
    attempts: int = 5,
    base: float = 2.0,
    cap: float = 60.0,
    sleep: Callable[[float], None] | None = None,  # None = time.sleep (looked up at call time)
) -> T:
    sleep = sleep or time.sleep
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:
            if not is_retryable(exc):
                raise  # a real bug (bad request, bad key): retrying won't help
            if attempt == attempts - 1:
                raise RetriesExhaustedError(f"gave up after {attempts} tries: {exc}") from exc
            delay = min(cap, base * 2**attempt)
            sleep(delay * (0.5 + random.random()))  # jitter: 50% to 150% of the delay
    raise AssertionError("unreachable")
