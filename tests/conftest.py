import pytest
from pydantic_ai import RunContext
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def run_context() -> RunContext[object]:
    """A minimal context for calling hooks directly."""
    return RunContext(deps=None, model=TestModel(), usage=RunUsage())


@pytest.fixture(autouse=True)
def fake_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Satisfy eager provider credential checks without touching a real key.

    Constructing an `Agent` resolves its provider, which raises without a key.
    No test here reaches the network, so placeholders keep runs hermetic even
    when the developer's real `.env` is present.
    """
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-google-key")
    monkeypatch.setenv("CODING_MODEL", "deepseek:deepseek-v4-pro")
    monkeypatch.setenv("ADVISOR_MODEL", "google:gemini-3.1-flash-lite")
