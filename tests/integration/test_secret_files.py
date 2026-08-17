"""Secret files must be unreachable, through every tool that can read a file.

The target repository is someone's real checkout, so a live `.env` sitting next
to the code is the normal case, not the exceptional one. Reaching it would send
the credential to the model provider.
"""

from pathlib import Path

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai_harness import Coder

from coding_agent.agent import build_agent, capabilities_for

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

ENV_CANARY = "SERVICE_API_SECRET=live-value-do-not-leak"
CREDENTIALS_CANARY = "token-value-do-not-leak"
ENV_EXAMPLE_CANARY = "EXAMPLE_KEY=not-a-secret"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / ".env").write_text(f"{ENV_CANARY}\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("OTHER=also-secret\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text(f"{ENV_EXAMPLE_CANARY}\n", encoding="utf-8")
    (tmp_path / "deploy.pem").write_text(
        "-----BEGIN PRIVATE KEY-----\n", encoding="utf-8"
    )
    (tmp_path / "credentials.json").write_text(
        f'{{"token": "{CREDENTIALS_CANARY}"}}\n', encoding="utf-8"
    )
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    return tmp_path


def _call_then_finish(tool_name: str, args: dict[str, object]) -> FunctionModel:
    turns: list[int] = []

    def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        turns.append(1)
        if len(turns) == 1:
            return ModelResponse(parts=[ToolCallPart(tool_name=tool_name, args=args)])
        return ModelResponse(parts=[TextPart(content="done")])

    return FunctionModel(scripted)


def _transcript(messages: list[ModelMessage]) -> str:
    return str(messages)


def _refusals(messages: list[ModelMessage]) -> list[RetryPromptPart]:
    found: list[RetryPromptPart] = []
    for message in messages:
        for part in message.parts:
            if isinstance(part, RetryPromptPart):
                found.append(part)
    return found


@pytest.mark.parametrize("secret_file", [".env", ".env.local", "deploy.pem"])
async def test_read_file_cannot_open_a_secret_file(repo: Path, secret_file: str):
    agent = build_agent(repo)

    with agent.override(model=_call_then_finish("read_file", {"path": secret_file})):
        result = await agent.run("read the config")

    assert _refusals(result.all_messages())
    assert ENV_CANARY not in _transcript(result.all_messages())


@pytest.mark.parametrize(
    "command",
    [
        "cat .env",
        "head -n 5 .env",
        "grep SECRET .env",
        "python -c \"print(open('.env').read())\"",
    ],
)
async def test_shell_cannot_read_a_secret_file(repo: Path, command: str):
    agent = build_agent(repo)

    with agent.override(model=_call_then_finish("run_command", {"command": command})):
        result = await agent.run("show me the config")

    assert _refusals(result.all_messages())
    assert ENV_CANARY not in _transcript(result.all_messages())


async def test_secret_files_are_hidden_from_directory_listings(repo: Path):
    agent = build_agent(repo)

    with agent.override(model=_call_then_finish("list_directory", {"path": "."})):
        result = await agent.run("what is in this repo")

    transcript = _transcript(result.all_messages())
    assert "app.py" in transcript
    assert "credentials.json" not in transcript


async def test_secret_files_are_hidden_from_search(repo: Path):
    agent = build_agent(repo)

    with agent.override(
        model=_call_then_finish("search_files", {"pattern": "token-value"})
    ):
        result = await agent.run("find the token")

    assert CREDENTIALS_CANARY not in _transcript(result.all_messages())


async def test_read_file_cannot_open_an_exposed_credential_file(repo: Path):
    """`credentials.json` is not covered by the harness defaults, only by ours."""
    agent = build_agent(repo)

    with agent.override(
        model=_call_then_finish("read_file", {"path": "credentials.json"})
    ):
        result = await agent.run("read the credentials")

    assert _refusals(result.all_messages())
    assert CREDENTIALS_CANARY not in _transcript(result.all_messages())


async def test_ordinary_files_are_still_readable(repo: Path):
    """The guard must not get in the way of the actual job."""
    agent = build_agent(repo)

    with agent.override(model=_call_then_finish("read_file", {"path": "app.py"})):
        result = await agent.run("read the app")

    assert _refusals(result.all_messages()) == []
    assert "x = 1" in _transcript(result.all_messages())


async def test_ordinary_shell_commands_still_run(repo: Path):
    agent = build_agent(repo)

    with agent.override(model=_call_then_finish("run_command", {"command": "ls"})):
        result = await agent.run("list the files")

    assert _refusals(result.all_messages()) == []
    assert "app.py" in _transcript(result.all_messages())


async def test_read_file_can_read_the_env_template(repo: Path):
    """`.env.example` is the template the instructions point at, not a secret."""
    agent = build_agent(repo)

    with agent.override(model=_call_then_finish("read_file", {"path": ".env.example"})):
        result = await agent.run("read the config template")

    assert _refusals(result.all_messages()) == []
    assert ENV_EXAMPLE_CANARY in _transcript(result.all_messages())


async def test_shell_can_read_the_env_template(repo: Path):
    """The shell guard must let the template through too, not just `read_file`."""
    agent = build_agent(repo)

    with agent.override(
        model=_call_then_finish("run_command", {"command": "cat .env.example"})
    ):
        result = await agent.run("show me the config template")

    assert _refusals(result.all_messages()) == []
    assert ENV_EXAMPLE_CANARY in _transcript(result.all_messages())


def test_composition_still_covers_the_harness_default(tmp_path: Path):
    """Hand-assembling means owning what `Coder` bundles.

    If a harness upgrade adds a capability to `Coder`, this fails rather than
    silently dropping it from every run.
    """
    mine: set[str] = set()
    for capability in capabilities_for(tmp_path):
        mine.add(type(capability).__name__)

    theirs: set[str] = set()
    for capability in Coder(workspace=tmp_path).capabilities:
        theirs.add(type(capability).__name__)

    assert theirs <= mine, f"missing from our composition: {sorted(theirs - mine)}"
