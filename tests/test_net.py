"""Retries, the request-rate limit and the answer cache used for outside services."""

from __future__ import annotations

import email.message
import logging
import threading
import urllib.error
from collections.abc import Callable

import pytest

from plancheck.net import (
    RateLimiter,
    TTLCache,
    failure_kind,
    is_transient,
    retry_after_s,
    timed_out,
    with_retries,
)


def http_error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://example.test/secret?q=1", code, "x", headers, None)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def failing(errors: list[BaseException], result: str = "ok") -> tuple[list[int], Callable[[], str]]:
    calls: list[int] = []

    def call() -> str:
        calls.append(1)
        if len(calls) <= len(errors):
            raise errors[len(calls) - 1]
        return result

    return calls, call


@pytest.mark.parametrize(
    ("error", "transient"),
    [
        (http_error(429), True),
        (http_error(503), True),
        (http_error(500), True),
        (http_error(400), False),
        (http_error(401), False),
        (urllib.error.URLError(ConnectionRefusedError()), True),
        (TimeoutError(), True),
        (ConnectionResetError(), True),
        (ValueError("bad json"), False),
    ],
)
def test_which_failures_are_worth_repeating(error: BaseException, transient: bool) -> None:
    assert is_transient(error) is transient


def test_timeouts_are_recognised_directly_and_inside_urllib() -> None:
    assert timed_out(TimeoutError())
    assert timed_out(urllib.error.URLError(TimeoutError()))
    assert not timed_out(urllib.error.URLError(ConnectionRefusedError()))
    assert not timed_out(http_error(504))


def test_failure_kind_names_no_url() -> None:
    assert failure_kind(http_error(503)) == "HTTP 503"
    assert failure_kind(TimeoutError()) == "TimeoutError"
    assert "secret" not in failure_kind(http_error(503))


@pytest.mark.parametrize(
    ("value", "seconds"), [("7", 7.0), ("0", 0.0), ("-1", None), ("Wed, 21 Oct", None)]
)
def test_retry_after_header(value: str, seconds: float | None) -> None:
    assert retry_after_s(http_error(429, value)) == seconds


def test_retry_after_is_absent_for_other_errors() -> None:
    assert retry_after_s(TimeoutError()) is None
    assert retry_after_s(http_error(429)) is None


def test_backoff_doubles_with_jitter_then_succeeds(caplog: pytest.LogCaptureFixture) -> None:
    clock = Clock()
    calls, call = failing([http_error(503), http_error(502)])
    with caplog.at_level(logging.WARNING, logger="plancheck.net"):
        result = with_retries(
            call,
            service="Stub",
            attempts=3,
            base_delay_s=2.0,
            sleep=clock.sleep,
            jitter=lambda: 1.0,
        )
    assert result == "ok"
    assert len(calls) == 3
    assert clock.slept == [2.0, 4.0]
    assert "Stub: HTTP 503 on attempt 1 of 3" in caplog.text
    assert "secret" not in caplog.text


def test_jitter_scales_the_wait_between_half_and_all() -> None:
    clock = Clock()
    _, call = failing([http_error(503)])
    with_retries(call, service="S", base_delay_s=2.0, sleep=clock.sleep, jitter=lambda: 0.0)
    assert clock.slept == [1.0]


def test_the_services_retry_after_wins_and_the_cap_holds() -> None:
    clock = Clock()
    _, call = failing([http_error(429, "5"), http_error(429, "600")])
    with_retries(call, service="S", max_delay_s=30.0, sleep=clock.sleep, jitter=lambda: 1.0)
    assert clock.slept == [5.0, 30.0]


def test_a_permanent_failure_is_raised_at_once() -> None:
    clock = Clock()
    calls, call = failing([http_error(401)])
    with pytest.raises(urllib.error.HTTPError):
        with_retries(call, service="S", sleep=clock.sleep)
    assert len(calls) == 1
    assert clock.slept == []


def test_the_last_transient_failure_is_raised_unchanged() -> None:
    clock = Clock()
    errors: list[BaseException] = [http_error(503), http_error(503), http_error(504)]
    calls, call = failing(errors)
    with pytest.raises(urllib.error.HTTPError) as raised:
        with_retries(call, service="S", attempts=3, sleep=clock.sleep)
    assert raised.value is errors[2]
    assert len(calls) == 3


def test_a_caller_can_narrow_what_is_retried() -> None:
    calls, call = failing([TimeoutError()])
    with pytest.raises(TimeoutError):
        with_retries(call, service="S", retry_if=lambda e: not timed_out(e))
    assert len(calls) == 1


def test_at_least_one_attempt() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        with_retries(lambda: "x", service="S", attempts=0)


def test_default_sleep_is_looked_up_per_call(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []
    monkeypatch.setattr("plancheck.net.time.sleep", slept.append)
    _, call = failing([http_error(503)])
    with_retries(call, service="S", base_delay_s=1.0, jitter=lambda: 1.0)
    assert slept == [1.0]


def test_rate_limiter_spaces_calls_evenly() -> None:
    clock = Clock()
    limiter = RateLimiter(120, clock=clock, sleep=clock.sleep)
    waits = [limiter.wait() for _ in range(3)]
    assert waits == [0.0, 0.5, 0.5]
    clock.now += 10  # after a pause, the next call starts at once
    assert limiter.wait() == 0.0


def test_rate_limiter_is_shared_across_threads() -> None:
    clock = Clock()
    lock = threading.Lock()

    def sleep(seconds: float) -> None:
        with lock:
            clock.slept.append(seconds)

    limiter = RateLimiter(60, clock=clock, sleep=sleep)
    threads = [threading.Thread(target=limiter.wait) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    # The clock does not move, so the five starts are booked 1 s apart.
    assert sorted(clock.slept) == [1.0, 2.0, 3.0, 4.0]


def test_rate_limiter_needs_a_positive_rate() -> None:
    with pytest.raises(ValueError, match="positive"):
        RateLimiter(0)


def test_cache_keeps_answers_until_they_expire() -> None:
    clock = Clock()
    cache: TTLCache[str, str | None] = TTLCache(60, clock=clock)
    assert cache.get("a") == (False, None)
    cache.put("a", "A")
    cache.put("none", None)
    assert cache.get("a") == (True, "A")
    assert cache.get("none") == (True, None)  # an unmatched answer is still an answer
    clock.now = 60
    assert cache.get("a") == (False, None)
    assert len(cache) == 1


def test_cache_drops_the_least_recently_used_entry() -> None:
    cache: TTLCache[str, int] = TTLCache(60, max_entries=2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.get("a")
    cache.put("c", 3)
    assert cache.get("b") == (False, None)
    assert cache.get("a") == (True, 1)
    assert cache.get("c") == (True, 3)


def test_cache_rejects_bad_limits() -> None:
    with pytest.raises(ValueError, match="ttl_s"):
        TTLCache(0)
    with pytest.raises(ValueError, match="max_entries"):
        TTLCache(1, max_entries=0)
