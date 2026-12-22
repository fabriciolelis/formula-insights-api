import logging
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
import pytest

from app.jolpica import JolpicaClient, default_limiter
from tests.fixtures.jolpica.record import fixture_path


class RecordingLimiter:
    """Stands in for the pyrate-limiter Limiter: counts acquisitions, never waits.

    It records the `blocking` argument of each call in `blocking_args`
    (`"default"` when the caller leaves it out), and says no to every
    call when built with `refuse=True`.
    """

    def __init__(self, refuse: bool = False) -> None:
        self.acquired = 0
        self.blocking_args: list[object] = []
        self.refuse = refuse

    def try_acquire(self, name: str = "pyrate", weight: int = 1,
                    blocking: object = "default", **_: object) -> bool:
        self.blocking_args.append(blocking)
        if self.refuse:
            return False
        self.acquired += weight
        return True


@pytest.fixture
def jolpica_http(monkeypatch) -> Callable:
    """Route the client's HTTP requests to a handler instead of the network."""
    real_client = httpx.Client

    def install(handler: Callable[[httpx.Request], httpx.Response]) -> None:
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(
            httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs)
        )

    return install


def recorded_response(request: httpx.Request) -> httpx.Response:
    path = urlsplit(str(request.url)).path.removeprefix("/")
    offset = int(request.url.params["offset"])
    return httpx.Response(200, content=fixture_path(path, offset).read_bytes())


def read_season(client: JolpicaClient, season: int) -> None:
    client.races(season)
    client.results(season)
    client.driver_standings(season)
    client.constructor_standings(season)


def test_default_limits_match_adr_006():
    rates = [(rate.limit, rate.interval) for rate in default_limiter().buckets()[0].rates]

    assert rates == [(1, 1_000), (18, 60_000), (450, 3_600_000)]


def test_each_client_gets_its_own_default_limiter():
    assert JolpicaClient().limiter is not JolpicaClient().limiter


def test_every_request_waits_for_the_shared_limiter(jolpica_http):
    limiter = RecordingLimiter()
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        assert limiter.acquired == len(sent), "request sent before acquiring the limiter"
        return recorded_response(request)

    jolpica_http(handler)
    client = JolpicaClient(base_url="https://example.test", limiter=limiter)

    read_season(client, 2024)
    requests_per_season = len(sent)
    read_season(client, 2024)  # a second season in the same run, as in a backfill

    assert requests_per_season > 4  # results span several pages
    assert limiter.acquired == len(sent) == 2 * requests_per_season


def test_every_request_asks_the_limiter_to_wait_for_a_slot(jolpica_http):
    handler, sent = answers()
    jolpica_http(handler)
    limiter = RecordingLimiter()

    read_season(JolpicaClient(base_url="https://example.test", limiter=limiter), 2024)

    assert len(limiter.blocking_args) == len(sent)
    assert set(limiter.blocking_args) == {True}, "a call relied on the limiter's default"


def test_a_refused_limiter_stops_the_read_before_any_request(jolpica_http):
    handler, sent = answers()
    jolpica_http(handler)
    client = JolpicaClient(base_url="https://example.test", limiter=RecordingLimiter(refuse=True))

    with pytest.raises(RuntimeError, match="rate limiter refused a request"):
        client.races(2024)

    assert sent == []


class RecordingSleep:
    """Stands in for time.sleep: records each wait, never sleeps."""

    def __init__(self) -> None:
        self.waits: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


def answers(*responses: httpx.Response | None) -> tuple[Callable, list[httpx.Request]]:
    """A handler that answers with the given responses in order, then recorded data.

    `None` in the sequence answers that one request with recorded data.
    """
    queue = list(responses)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        answer = queue.pop(0) if queue else None
        return answer or recorded_response(request)

    return handler, sent


def rate_limited(retry_after: str | None = "40") -> httpx.Response:
    headers = {"Retry-After": retry_after} if retry_after is not None else {}
    return httpx.Response(429, headers=headers)


def client_with(sleep: RecordingSleep, limiter=None) -> JolpicaClient:
    return JolpicaClient(base_url="https://example.test", limiter=limiter or RecordingLimiter(),
                         sleep=sleep)


def test_a_429_is_retried_after_the_time_jolpica_asks_for(jolpica_http):
    handler, sent = answers(rate_limited("40"))
    jolpica_http(handler)
    sleep, limiter = RecordingSleep(), RecordingLimiter()

    races = client_with(sleep, limiter).races(2024)

    assert len(races) == 24
    assert sleep.waits == [40]
    assert len(sent) == 2
    assert limiter.acquired == 2, "the retry waits for the limiter too"


def test_a_429_without_retry_after_waits_a_minute(jolpica_http):
    handler, _ = answers(rate_limited(None))
    jolpica_http(handler)
    sleep = RecordingSleep()

    client_with(sleep).races(2024)

    assert sleep.waits == [60]


def test_a_retry_after_above_two_minutes_fails_at_once(jolpica_http):
    handler, sent = answers(rate_limited("121"))
    jolpica_http(handler)
    sleep = RecordingSleep()

    with pytest.raises(httpx.HTTPStatusError) as error:
        client_with(sleep).races(2024)

    assert error.value.response.status_code == 429
    assert sleep.waits == []
    assert len(sent) == 1


def test_a_sixth_429_for_the_same_request_fails(jolpica_http):
    handler, sent = answers(*(rate_limited("10") for _ in range(6)))
    jolpica_http(handler)
    sleep = RecordingSleep()

    with pytest.raises(httpx.HTTPStatusError) as error:
        client_with(sleep).races(2024)

    assert error.value.response.status_code == 429
    assert sleep.waits == [10] * 5
    assert len(sent) == 6


def test_each_request_gets_its_own_retries(jolpica_http):
    five = [rate_limited("1") for _ in range(5)]
    handler, sent = answers(*five, None, *five)
    jolpica_http(handler)
    sleep = RecordingSleep()

    client = client_with(sleep)
    client.races(2024)
    client.races(2024)

    assert sleep.waits == [1] * 10
    assert client.retries == 10, "the client counts every retry for the import summary"
    assert len(sent) == 12


def test_other_http_errors_are_not_retried(jolpica_http):
    handler, sent = answers(httpx.Response(503, headers={"Retry-After": "5"}))
    jolpica_http(handler)
    sleep = RecordingSleep()

    with pytest.raises(httpx.HTTPStatusError) as error:
        client_with(sleep).races(2024)

    assert error.value.response.status_code == 503
    assert sleep.waits == []
    assert len(sent) == 1


def test_each_wait_is_logged_with_its_reason_and_length(jolpica_http, caplog):
    handler, _ = answers(rate_limited("40"))
    jolpica_http(handler)

    with caplog.at_level(logging.WARNING, logger="app.jolpica"):
        client_with(RecordingSleep()).races(2024)

    [record] = caplog.records
    assert "429" in record.getMessage() and "40" in record.getMessage()
    assert record.wait_seconds == 40
    assert record.attempt == 1
