"""Calling outside services: retries with backoff, a request-rate limit and a small cache.

PlanCheck calls two services, the U.S. Census geocoder and the language model behind the
explanations. Both are reached with the standard library, and both use the helpers here:

- ``with_retries`` repeats a call that failed for a reason that may pass: a dropped
  connection, a timeout, or HTTP 429, 500, 502, 503 or 504. The wait doubles after each
  attempt, with jitter, and a ``Retry-After`` header from the service takes precedence.
  Any other error, such as HTTP 400 or 401, is raised at once, because repeating the
  same request cannot fix it.
- ``RateLimiter`` spaces out the start of calls that share it, across threads.
- ``TTLCache`` keeps recent answers for a fixed time, so the same question is not sent
  to a service twice in a row.

Log lines name the service and the kind of failure only. They never include a request
URL, an address, a prompt or a key.
"""

from __future__ import annotations

import logging
import random
import threading
import time
import urllib.error
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Generic, TypeVar

T = TypeVar("T")
K = TypeVar("K", bound=Hashable)
V = TypeVar("V")

log = logging.getLogger(__name__)

TRANSIENT_STATUS = frozenset({429, 500, 502, 503, 504})


def is_transient(error: BaseException) -> bool:
    """True if the same request might succeed when sent again."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code in TRANSIENT_STATUS
    return isinstance(error, (urllib.error.URLError, TimeoutError, ConnectionError))


def timed_out(error: BaseException) -> bool:
    """True if the failure was a timeout, raised directly or wrapped by urllib."""
    if isinstance(error, urllib.error.URLError) and not isinstance(error, urllib.error.HTTPError):
        return isinstance(error.reason, TimeoutError)
    return isinstance(error, TimeoutError)


def failure_kind(error: BaseException) -> str:
    """A short description of a failure that is safe to log: no URL, no request body."""
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    return type(error).__name__


def retry_after_s(error: BaseException) -> float | None:
    """The wait a service asked for in a ``Retry-After`` header, in seconds, if any."""
    if not isinstance(error, urllib.error.HTTPError) or error.headers is None:
        return None
    value = error.headers.get("Retry-After")
    try:
        seconds = float(value) if value is not None else None
    except ValueError:
        return None  # the HTTP-date form is not used by these services
    return seconds if seconds is not None and seconds >= 0 else None


def with_retries(
    call: Callable[[], T],
    *,
    service: str,
    attempts: int = 3,
    base_delay_s: float = 1.0,
    max_delay_s: float = 30.0,
    sleep: Callable[[float], None] | None = None,
    jitter: Callable[[], float] | None = None,
    retry_if: Callable[[BaseException], bool] = is_transient,
) -> T:
    """Run ``call``, repeating it after a transient failure, at most ``attempts`` times.

    The wait before attempt n + 1 is ``base_delay_s * 2**(n - 1)``, scaled by a random
    factor between 0.5 and 1 so that parallel callers do not retry in step, and capped at
    ``max_delay_s``. ``retry_if`` decides which failures are worth repeating. The last
    failure is raised unchanged.
    """
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    # Looked up per call, so a test can replace time.sleep.
    sleep = sleep or time.sleep
    jitter = jitter or random.random
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except Exception as error:
            if attempt == attempts or not retry_if(error):
                raise
            asked = retry_after_s(error)
            backoff = base_delay_s * 2 ** (attempt - 1) * (0.5 + jitter() / 2)
            delay = min(max_delay_s, asked if asked is not None else backoff)
            log.warning(
                "%s: %s on attempt %d of %d; retrying in %.1f s",
                service,
                failure_kind(error),
                attempt,
                attempts,
                delay,
            )
            sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover


class RateLimiter:
    """Lets at most ``per_minute`` calls start in any minute, evenly spaced.

    ``wait`` blocks until the caller may start. Threads queue in the order they call it.
    """

    def __init__(
        self,
        per_minute: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if per_minute <= 0:
            raise ValueError("per_minute must be positive")
        self.interval_s = 60.0 / per_minute
        self._clock = clock
        self._sleep = sleep
        self._next = float("-inf")
        self._lock = threading.Lock()

    def wait(self) -> float:
        """Block until this call may start. Returns the time waited, in seconds."""
        with self._lock:
            now = self._clock()
            start = max(now, self._next)
            self._next = start + self.interval_s
        delay = start - now
        if delay > 0:
            self._sleep(delay)
        return delay


class TTLCache(Generic[K, V]):
    """Answers kept for ``ttl_s`` seconds, at most ``max_entries`` of them, thread-safe.

    When full, the entry used least recently is dropped first.
    """

    def __init__(
        self,
        ttl_s: float,
        max_entries: int = 256,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_s <= 0 or max_entries < 1:
            raise ValueError("ttl_s must be positive and max_entries at least 1")
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self._clock = clock
        self._entries: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: K) -> tuple[bool, V | None]:
        """``(True, value)`` for a fresh entry, else ``(False, None)``.

        The flag is separate because ``None`` is a value worth caching: an address the
        geocoder could not match.
        """
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return False, None
            expires, value = entry
            if self._clock() >= expires:
                del self._entries[key]
                return False, None
            self._entries.move_to_end(key)
            return True, value

    def put(self, key: K, value: V) -> None:
        with self._lock:
            self._entries[key] = (self._clock() + self.ttl_s, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
