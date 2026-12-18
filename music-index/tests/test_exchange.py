from io import BytesIO

import pytest

from music_index import exchange


def test_reference_rates_are_cached_and_reused_on_failure(monkeypatch):
    xml = b"""<Envelope xmlns="urn:example"><Cube><Cube time="2026-01-01">
        <Cube currency="USD" rate="1.25" /></Cube></Cube></Envelope>"""
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        if len(calls) > 1:
            raise TimeoutError
        return BytesIO(xml)

    monkeypatch.setattr(exchange, "urlopen", fetch)
    cache = exchange.ExchangeRates()
    expected = {"date": "2026-01-01", "rates": {"USD": 1.25}}
    assert cache.get() == cache.get() == expected
    assert calls == [exchange.SOURCE]
    cache.refresh_at = 0
    assert cache.get() == expected
    assert len(calls) == 2


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"<root/>",
        b"""<root><Cube time="2026-01-01">
  <Cube currency="EUR" rate="0"/></Cube></root>""",
    ],
)
def test_invalid_rates_do_not_break_browsing(monkeypatch, data):
    monkeypatch.setattr(exchange, "urlopen", lambda url, timeout: BytesIO(data))
    assert exchange.ExchangeRates().get() is None
