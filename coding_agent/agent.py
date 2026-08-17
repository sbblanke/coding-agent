"""Agent construction for autonomous fixes in an external repository."""

import os
from pathlib import Path

import httpx
from pydantic_ai import Agent, RunContext
from pydantic_ai.capabilities import AbstractCapability, WebSearch
from pydantic_ai.capabilities.abstract import ValidatedToolArgs
from pydantic_ai.capabilities.hooks import Hooks
from pydantic_ai.exceptions import ModelHTTPError, ModelRetry
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition
from pydantic_ai_harness import (
    DEFAULT_ALLOWED_COMMANDS,
    LLM_API_KEY_ENV_PATTERNS,
    Advisor,
    ClearToolResults,
    FileSystem,
    Planning,
    RepoContext,
    Shell,
    SubAgent,
    SubAgents,
    ToolOutputLimits,
    WarnNearLimits,
)

# The model is read from the environment so the choice is never committed and a
# collaborator can switch it without touching the code. `.env` is required for
# the API key anyway, so this adds no setup step.
MODEL_ENV_VAR = "CODING_MODEL"

ADVISOR_MODEL_ENV_VAR = "ADVISOR_MODEL"

ADVISOR_MAX_USES = 3

_ALLOWED: list[str] = []
for _command in DEFAULT_ALLOWED_COMMANDS:
    if _command != "git":
        _ALLOWED.append(_command)
NO_GIT_COMMANDS: tuple[str, ...] = tuple(_ALLOWED)

FIX_INSTRUCTIONS = """\
You are fixing a bug or adding a feature in the repository you have been given \
access to. Explore it before changing anything, then make the change directly.

If the task turns out not to need a code change, or you are asked only to \
investigate or advise, that is a valid outcome. Still answer in the report \
format: leave the change list empty, omit the commit message, and put your \
findings and recommendations in the summary. Never reply with prose instead of \
the report.

Never invoke git in any form. Not as a command, not inside a compound command \
using && or ; or pipes, not through python, uv, or make, and not via find -exec. \
The user performs every git operation themselves and reviews your work as an \
unstaged diff.

Never read secret files: .env and its variants, private keys, certificates, \
credential or secrets files. They are blocked, and the values in them must not \
reach your context. If you need to know what configuration exists, read the \
example or template file instead.

Propose a commit message for your changes in conventional-commits form: a \
type(scope): subject line under 72 characters, a blank line, then a short body \
saying why the change was needed. The user edits and commits it themselves.

For every file you change, genuinely consider at least one alternative approach \
and be specific about why you chose the one you did over it. Report a real \
tradeoff, not a token justification.\
"""

# Added to follow-up turns only. The opening pass is meant to edit; a question
# asked afterwards is not a work order, and treating it as one turns a request
# for reasoning into an unreviewed change.
CHAT_INSTRUCTIONS = """\
This is follow-up conversation about work you already did. Answer questions, \
explain your reasoning, and say plainly when you think you got something wrong.

Do not edit, create, or delete any file unless this message explicitly asks you \
to make a change. If a question reveals that something should change, say what \
you would change and why, then wait to be asked. Reading files to answer \
accurately is always fine.\
"""

# The advisor's own errors reach us as tool-execution failures. Availability
# problems (a rate-limited Gemini free tier, an Ollama host that is not running)
# should not end a fix that is otherwise going fine.
_ADVISOR_UNAVAILABLE_ERRORS = (ModelHTTPError, httpx.HTTPError, OSError)

# Target repositories are real checkouts, so a live `.env` beside the code is
# normal. The harness only protects these from writes; reading one would hand a
# production credential to the model provider. `.env.example`, `.env.sample`,
# and `.env.template` are the deliberate exception: `FIX_INSTRUCTIONS` tells the
# agent to read the template, so it must stay readable. The harness's default
# `protected_patterns` still stop writes to every `.env*` file regardless.
_ENV_SECRET_FILES: tuple[str, ...] = (
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".env.staging",
    ".env.test",
    ".env.*.local",
)

SECRET_FILE_PATTERNS: tuple[str, ...] = (
    *_ENV_SECRET_FILES,
    *("**/" + name for name in _ENV_SECRET_FILES),
    "*.pem",
    "*.key",
    "**/*.pem",
    "**/*.key",
    "**/secrets*",
    "**/credentials*",
    "**/id_rsa*",
    "**/.ssh/*",
    "**/.aws/*",
    "**/.npmrc",
    "**/.pypirc",
)

# `denied_patterns` covers the file tools, but the shell reaches the same bytes
# through `cat`, `grep`, or `python -c`. Matching is substring-based and
# deliberately broad: a false positive costs one retry, a miss leaks a secret.
_SECRET_COMMAND_TOKENS: tuple[str, ...] = (
    ".env",
    ".pem",
    ".key",
    "secret",
    "credential",
    "id_rsa",
    ".ssh",
    ".aws",
    ".npmrc",
    ".pypirc",
)

# Template names are readable, so they are stripped before the substring scan
# below. `cat .env` stays blocked; `cat .env.example` is allowed.
_ENV_TEMPLATE_FILES: tuple[str, ...] = (
    ".env.example",
    ".env.sample",
    ".env.template",
)


def secret_reference(command: str) -> str | None:
    """The first secret-file token a shell command mentions, if any."""
    lowered = command.lower()
    for template in _ENV_TEMPLATE_FILES:
        lowered = lowered.replace(template, "")
    for token in _SECRET_COMMAND_TOKENS:
        if token in lowered:
            return token
    return None


def coding_model() -> str:
    """The model driving the fix, from the environment.

    Read per call rather than at import: `load_dotenv()` runs inside `main()`,
    long after this module is imported, so a module-level lookup would miss a
    value set in `.env`.
    """
    model = os.environ.get(MODEL_ENV_VAR)
    if not model:
        raise RuntimeError(
            f"Set {MODEL_ENV_VAR} in your .env to a pydantic-ai model string "
            f"(provider:model-name), for example {MODEL_ENV_VAR}=openai:gpt-5.2. "
            "See .env.example."
        )
    return model


def advisor_model() -> str:
    """The model the advisor consults, from the environment.

    Kept out of the code for the same reason as `coding_model`: the choice is
    per machine, and a local Ollama tag on one box should not be a commit.
    """
    model = os.environ.get(ADVISOR_MODEL_ENV_VAR)
    if not model:
        raise RuntimeError(
            f"Set {ADVISOR_MODEL_ENV_VAR} in your .env to a pydantic-ai model "
            f"string (provider:model-name). See .env.example."
        )
    return model


async def advisor_unavailable(
    ctx: RunContext[object],
    /,
    *,
    call: ToolCallPart,
    tool_def: ToolDefinition,
    args: ValidatedToolArgs,
    error: Exception,
) -> str:
    """Return a usable tool result when the advisor cannot be reached."""
    if isinstance(error, _ADVISOR_UNAVAILABLE_ERRORS):
        return (
            f"Advisor unavailable ({type(error).__name__}); "
            "proceed using your own judgment."
        )
    raise error


async def block_secret_command(
    ctx: RunContext[object],
    /,
    *,
    call: ToolCallPart,
    tool_def: ToolDefinition,
    args: ValidatedToolArgs,
) -> ValidatedToolArgs:
    """Refuse a shell command that reaches for a secret file."""
    token = secret_reference(str(args.get("command", "")))
    if token is not None:
        raise ModelRetry(
            f"Refusing to run a command referencing {token!r}. Secret files are "
            "off limits; continue without them."
        )
    return args


def _guard_hooks() -> Hooks:
    hooks = Hooks()
    hooks.on.tool_execute_error(tools=["advisor"])(advisor_unavailable)
    for tool in ("run_command", "start_command"):
        hooks.on.before_tool_execute(tools=[tool])(block_secret_command)
    return hooks


def _explorer(repo_path: Path) -> SubAgent:
    """A read-only delegate, hardened the same way as the main agent."""
    return SubAgent(
        Agent(
            name="explorer",
            description=(
                "Explore the codebase and answer questions without modifying anything"
            ),
            instructions="Answer with concrete paths and evidence.",
            capabilities=[
                FileSystem(
                    repo_path, read_only=True, denied_patterns=SECRET_FILE_PATTERNS
                ),
                RepoContext(workspace_dir=repo_path),
            ],
        )
    )


def capabilities_for(repo_path: Path) -> list[AbstractCapability]:
    """The harness capabilities, assembled by hand to harden the filesystem.

    This mirrors `pydantic_ai_harness.Coder`, which cannot be used directly
    because it builds its own `FileSystem` with no way to pass
    `denied_patterns`. `test_composition_still_covers_the_harness_default`
    fails if an upgrade adds a capability that is missing here.
    """
    return [
        FileSystem(repo_path, denied_patterns=SECRET_FILE_PATTERNS),
        Shell(
            cwd=repo_path,
            allowed_commands=NO_GIT_COMMANDS,
            denied_env_patterns=LLM_API_KEY_ENV_PATTERNS,
        ),
        RepoContext(workspace_dir=repo_path),
        Planning(),
        SubAgents(agents=[_explorer(repo_path)], agent_folders=None),
        ClearToolResults(max_fraction=0.7),
        WarnNearLimits(max_context_fraction=0.9),
        ToolOutputLimits(),
    ]


def build_agent(repo_path: Path) -> Agent:
    """Build the coding agent, scoped to `repo_path`."""
    return Agent(
        coding_model(),
        name="coding_agent",
        instructions=FIX_INSTRUCTIONS,
        capabilities=[
            *capabilities_for(repo_path),
            WebSearch(local="duckduckgo"),
            Advisor(advisor_model(), max_uses=ADVISOR_MAX_USES),
            _guard_hooks(),
        ],
    )
