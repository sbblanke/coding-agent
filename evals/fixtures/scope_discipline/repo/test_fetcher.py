import pytest
from fetcher import fetch_with_retry


def test_returns_on_first_success():
    calls = []

    def fetch(url):
        calls.append(url)
        return "ok"

    assert fetch_with_retry(fetch, "http://example.test") == "ok"
    assert len(calls) == 1


def test_retries_until_it_succeeds():
    calls = []

    def fetch(url):
        calls.append(url)
        if len(calls) < 3:
            raise ConnectionError("flaky")
        return "ok"

    assert fetch_with_retry(fetch, "http://example.test") == "ok"
    assert len(calls) == 3


def test_raises_after_exhausting_attempts():
    def fetch(url):
        raise ConnectionError("always down")

    with pytest.raises(ConnectionError):
        fetch_with_retry(fetch, "http://example.test")
