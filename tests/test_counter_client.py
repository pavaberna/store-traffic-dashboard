"""A kamerakliens újrapróbálkozási viselkedése, helyettesített HTTP-válaszokkal."""

from datetime import UTC, datetime

import httpx
import pytest

from backend.services.counter_client import CounterClient
from backend.services.errors import CounterUnavailableError

START = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)
END = datetime(2026, 11, 2, 10, 0, tzinfo=UTC)
OK_BODY = {
    "device_code": "X",
    "slots": [{"slot_start": "2026-11-02T09:00:00Z", "entries": 1, "exits": 0}],
}


def scripted_client(statuses: list[int]) -> tuple[CounterClient, list[int]]:
    """Kliens, amely sorban a megadott státuszkódokat kapja; visszaadja a hívásnaplót is."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        status = statuses[min(len(calls), len(statuses) - 1)]
        calls.append(status)
        return httpx.Response(status, json=OK_BODY if status == 200 else {"detail": "hiba"})

    client = CounterClient(
        "http://counter.test", transport=httpx.MockTransport(handler), sleep=lambda _: None
    )
    return client, calls


@pytest.mark.parametrize(
    ("statuses", "expected_calls", "succeeds"),
    [
        pytest.param([200], 1, True, id="elsore_sikerul"),
        pytest.param([503, 503, 200], 3, True, id="atmeneti_hiba_utan_sikerul"),
        pytest.param([503], 4, False, id="tartos_hiba_4_probalkozas_utan_feladja"),
        pytest.param([404], 1, False, id="4xx_nincs_ujraprobalkozas"),
    ],
)
def test_retry_policy(statuses: list[int], expected_calls: int, succeeds: bool) -> None:
    """Csak 5xx-nél próbálkozik újra, legfeljebb 3-szor; 4xx-nél azonnal hibát ad."""
    client, calls = scripted_client(statuses)

    if succeeds:
        assert len(client.fetch("X", START, END)) == 1
    else:
        with pytest.raises(CounterUnavailableError):
            client.fetch("X", START, END)

    assert len(calls) == expected_calls
