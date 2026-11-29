"""Client-side rate limiting, so we stay under the free tier instead of hitting 429s.

Gemini's free tier limits BOTH requests per minute (RPM) and input tokens per
minute (TPM). Late agent steps resend the whole history (~20k tokens), so TPM is
usually the limit that bites, not RPM.

Sliding window: remember (time, tokens) for every request in the last 60 seconds;
before a new request, wait until both totals have room.
"""

import time
from collections import deque
from collections.abc import Callable

WINDOW = 60.0  # seconds


class RateLimiter:
    def __init__(
        self,
        rpm: int,
        tpm: int,
        clock: Callable[[], float] = time.monotonic,  # injectable, so tests don't really wait
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.rpm, self.tpm = rpm, tpm
        self.clock, self.sleep = clock, sleep
        self.events: deque[tuple[float, int]] = deque()  # (when, input tokens)

    def acquire(self, tokens: int) -> None:
        """Block until a request of about `tokens` input tokens fits, then record it."""
        while True:
            now = self.clock()
            while self.events and now - self.events[0][0] >= WINDOW:
                self.events.popleft()  # forget requests older than a minute
            used = sum(t for _, t in self.events)
            fits_rpm = len(self.events) < self.rpm
            # (a single request bigger than tpm still goes when the window is empty)
            fits_tpm = used + tokens <= self.tpm or not self.events
            if fits_rpm and fits_tpm:
                self.events.append((now, tokens))
                return
            # wait until the oldest request leaves the window, then check again
            self.sleep(WINDOW - (now - self.events[0][0]) + 0.05)

    def correct_last(self, actual_tokens: int) -> None:
        """Replace the estimate for the last request with the real count from the API."""
        if self.events:
            when, _ = self.events.pop()
            self.events.append((when, actual_tokens))
