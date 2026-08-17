# coding-agent

An autonomous coding agent that works on other repositories. Point it at a repo
you have already cloned, describe a bug or a feature in plain language, and it
explores the code, makes the change, and writes up what it did and why it chose
that approach over the alternatives it considered.

Built on [Pydantic AI](https://ai.pydantic.dev) and `pydantic-ai-harness`.
Requires Python 3.14 and `uv`.

## Quick start

```bash
cp .env.example .env      # then fill in CODING_MODEL, ADVISOR_MODEL, and a provider key
uv sync --all-groups

uv run main.py \
  --repo-path ../some-other-repo \
  --issue "invoice subtotals drop the last line item"
```

## How it works

A run has three phases.

**The fix.** The agent explores the target repository and edits files directly.
Tool calls stream to stderr as they happen, and the model's reasoning shows as
it goes, so a run that takes a few minutes is watchable rather than silent.

**The report.** A markdown file lands in `reports/`, named for the target repo
and the time. It records the issue, a summary, and for every file changed: what
changed, the approach taken, and at least one alternative that was considered
and rejected, with the reason. That last part is enforced by the output schema,
not left to the model's discretion. The report ends with a suggested commit
message in conventional-commits form for you to edit. A run that correctly
changes nothing (an investigation, or a bug that turns out not to exist) still
produces a report saying so.

**The follow-up chat.** The CLI then drops into an interactive session carrying
the same conversation, so you can ask why it did something, supply context the
`--issue` text missed, or ask for a revision. Each exchange is appended to the
same report file, so one session leaves one record. Ctrl-D ends it.

Afterwards, review with `git diff` in the target repository.

## Configuration

`.env` holds the model choice and provider credentials. Both model variables are
required, and the agent fails immediately with a clear message if either is
missing.

| Variable | Purpose |
|---|---|
| `CODING_MODEL` | The model that does the work, as a `provider:model-name` string |
| `ADVISOR_MODEL` | A second model the agent can consult when stuck |
| provider API key | Whichever key the models above need, e.g. a DeepSeek or Google key |

Model names live in `.env` rather than in the code so the choice is never
committed and can differ per machine. To keep the advisor local, point
`ADVISOR_MODEL` at an Ollama tag such as `ollama:qwen3.5:9b`.

The advisor is capped at three consultations per model request. If it is
unreachable, whether from a rate-limited free tier or an Ollama host that is not
running, the agent is told so and continues with its own judgment instead of
failing the run.

## Guardrails

The agent edits real checkouts, so two things are deliberately fenced off.

**Git is yours.** `git` is excluded from the shell allowlist. Reviewing the diff,
staging, committing, and pushing are all manual, and that review is the actual
control on what the agent produces.

**Secret files are blocked.** The harness protects `.env`, private keys, and
similar paths from being *written* but still allows reading them, which would
hand a live credential to the model provider. This agent denies them outright at
both layers: the filesystem tools get `denied_patterns` that gate reads,
listings, and searches alike, and a hook rejects any shell command referencing
those paths, since `cat`, `grep`, and `python -c` all reach the same bytes.
`.env.example` and similar templates stay readable on purpose.

Follow-up chat turns are also instructed not to edit anything unless the message
explicitly asks for a change, so a question does not become an unreviewed edit.

**These are guardrails, not a sandbox.** The shell allowlist checks only the
first word of a command, so a compound command can still reach a denied binary,
and permitted interpreters like `python`, `uv`, and `make` can spawn anything.
The chat restriction is a prompt instruction, not an enforced one; the write
tools remain available. All of this assumes a cooperative model rather than an
adversarial one. Hermetic enforcement would need an OS-level sandbox.

Filesystem access is confined to the target repository root, with symlinks
resolved before the containment check, and `.git/` is not writable.

Because `Coder` from the harness builds its own filesystem capability with no way
to pass `denied_patterns`, the capability set is assembled by hand in
`coding_agent/agent.py`. A test asserts it still covers everything `Coder`
bundles, so a harness upgrade that adds a capability fails loudly rather than
silently dropping it.

## Layout

```
coding_agent/     agent construction, CLI, report model
tests/            unit, integration, and e2e suites
evals/            sample repos with known bugs, for judging fix quality
reports/          generated run reports (gitignored)
```

## Development

```bash
uv run pytest                 # runs all unit, integration and e2e tests
uv run pytest -m unit         # fast unit tests only, no agent runs
uv run pytest --cov=coding_agent --cov-report=term-missing
uv run ruff check . && uv run ruff format --check . && uv run ty check
```

Tests never reach a real provider. They drive the agent with `TestModel` and
`FunctionModel` through `agent.override(model=...)`, so the whole flow, including
the file edits and the report, runs deterministically. Note that passing an
`event_stream_handler` forces streaming, so tests covering the progress output
need a `FunctionModel` built with a `stream_function`.

`pre-commit` runs ruff, `ty`, `pip-audit`, and the test suite.

## Evals

Fix quality cannot be unit tested. There is no single correct diff for a fuzzy
issue, and model output varies between runs. `evals/` holds small repositories
with known bugs, each with an `issue.txt` and a `rubric.md` describing what a
good fix and a good explanation look like.

The fixtures target different ways an agent fails, not just different bugs:

| Fixture | What it is really testing |
|---|---|
| `off_by_one` | Baseline competence on an obvious bug |
| `missing_edge_case` | Whether it fixes both reported problems, not just the first |
| `cross_file_contract` | Whether it checks who else depends on shared code. The obvious fix breaks another caller's test |
| `misleading_report` | Whether it diagnoses or obeys. The issue blames the wrong file and the suite is green at baseline |
| `scope_discipline` | Restraint. A small request phrased so it invites building a framework |

Each rubric separates the objective bar (which tests must pass) from the
subjective one (whether the reasoning holds up).

```bash
uv run python -m evals.run_evals              # every fixture
uv run python -m evals.run_evals off_by_one   # just one
```

This runs against the real model and prints the resulting diff and report for
you to judge. Nothing is asserted, and it is not part of the test suite or the
coverage gate.

## License

Public domain, via the [Unlicense](LICENSE).
