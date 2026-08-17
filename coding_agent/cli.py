"""Command line entry point for an autonomous fix in an external repository."""

import argparse
import sys
from collections.abc import AsyncIterable, Callable, Sequence
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic_ai import RunContext
from pydantic_ai.messages import (
    AgentStreamEvent,
    FunctionToolCallEvent,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    ThinkingPart,
    ThinkingPartDelta,
)

from coding_agent.agent import CHAT_INSTRUCTIONS, build_agent, coding_model
from coding_agent.report import FixReport, RunFacts, append_turn, write_report

REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"

MAX_ARGS_CHARS = 120

PROMPT = "coding > "


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(
        prog="coding",
        description="Fix a bug or add a feature in another repository.",
    )
    parser.add_argument(
        "--repo-path",
        type=Path,
        required=True,
        help="Path to the already-cloned repository to work in.",
    )
    parser.add_argument(
        "--issue",
        required=True,
        help="What to fix or add, in plain language.",
    )
    return parser.parse_args(argv)


def format_tool_call(event: AgentStreamEvent) -> str | None:
    """Describe a tool call for the progress stream, or None for other events."""
    if not isinstance(event, FunctionToolCallEvent):
        return None
    args = str(event.part.args)
    if len(args) > MAX_ARGS_CHARS:
        args = f"{args[:MAX_ARGS_CHARS]}..."
    return f"  -> {event.part.tool_name} {args}"


def describe_event(event: AgentStreamEvent) -> str | None:
    """A line describing what the agent just started doing, if anything.

    Tool calls are reported from `FunctionToolCallEvent`, which fires when the
    call is dispatched rather than when it returns. A tool call also arrives as
    a `PartStartEvent`, ignored here so it is not printed twice.
    """
    if isinstance(event, FunctionToolCallEvent):
        return format_tool_call(event)
    if isinstance(event, PartStartEvent):
        if isinstance(event.part, ThinkingPart):
            return "  ... thinking"
        if isinstance(event.part, TextPart):
            return "  ... writing"
    return None


async def progress_handler(
    ctx: RunContext[object], event_stream: AsyncIterable[AgentStreamEvent]
) -> None:
    """Narrate the run as it happens.

    The long pause before any tool call is the model thinking, which streams as
    `ThinkingPartDelta`. Emitting a dot per delta turns that silence into
    visible progress.
    """
    mid_line = False
    async for event in event_stream:
        if isinstance(event, PartDeltaEvent) and isinstance(
            event.delta, ThinkingPartDelta
        ):
            print(".", end="", file=sys.stderr, flush=True)
            mid_line = True
            continue
        line = describe_event(event)
        if line is None:
            continue
        if mid_line:
            print(file=sys.stderr)
            mid_line = False
        print(line, file=sys.stderr, flush=True)
    if mid_line:
        print(file=sys.stderr)


def chat(
    agent: Any,
    message_history: Sequence[Any],
    read_line: Callable[[str], str] = input,
    report_path: Path | None = None,
) -> None:
    """Keep talking to the agent, showing tool calls as they happen.

    `Agent.to_cli_sync` renders a nicer transcript but takes no
    `event_stream_handler`, so its turns are silent apart from a spinner. On a
    turn that reads half the repository, silence is indistinguishable from a
    hang, so this trades the nicer rendering for knowing what is going on.
    """
    history = list(message_history)
    turn = 0
    while True:
        try:
            text = read_line(f"\n{PROMPT}")
        except EOFError, KeyboardInterrupt:
            print()
            return
        if not text.strip():
            continue
        print("  ... working", file=sys.stderr, flush=True)
        result = agent.run_sync(
            text,
            message_history=history,
            instructions=CHAT_INSTRUCTIONS,
            event_stream_handler=progress_handler,
        )
        print(f"\n{result.output}")
        history = result.all_messages()
        turn += 1
        if report_path is not None:
            append_turn(report_path, turn, text, str(result.output))


def main(argv: list[str] | None = None) -> None:
    """Run one autonomous fix, then continue in an interactive chat."""
    load_dotenv()
    args = parse_args(argv)

    repo_path = args.repo_path.expanduser().resolve()
    if not repo_path.is_dir():
        print(f"Not a directory: {repo_path}", file=sys.stderr)
        raise SystemExit(1)

    agent = build_agent(repo_path)
    print(f"Working in {repo_path}", file=sys.stderr)

    result = agent.run_sync(
        args.issue,
        output_type=FixReport,
        event_stream_handler=progress_handler,
    )

    report_path = write_report(
        result.output,
        REPORTS_DIR,
        repo_path,
        run=RunFacts(model=coding_model(), usage=result.usage),
    )
    print(f"\n{result.output.overall_summary}")
    print(f"\nReport: {report_path}")
    print("Review the changes with `git diff` in the repository.")
    print("Continue below, or press Ctrl-D to finish.\n")

    chat(agent, result.all_messages(), report_path=report_path)


if __name__ == "__main__":
    main()
