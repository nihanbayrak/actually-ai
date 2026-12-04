"""actually-ai: how much of your coding agent's time was the model?"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import timedelta
from pathlib import Path

from . import __version__
from .ledger import DEFAULT_AI_TOOLS, DEFAULT_HUMAN_TOOLS, build
from .parse import find_sessions, latest_session, read_session
from .report import render

DEFAULT_ROOT = Path("~/.claude/projects")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="actually-ai",
        description="Split a Claude Code session's time into model, tools and you. "
                    "Runs locally and never prints prompt text, model output or tool input.",
    )
    p.add_argument("paths", nargs="*", type=Path,
                   help="transcript .jsonl files or folders of them "
                        "(default: your most recent session under ~/.claude/projects)")
    p.add_argument("--all", action="store_true",
                   help="every session under ~/.claude/projects instead of the latest")
    p.add_argument("--idle", type=float, default=30, metavar="MINUTES",
                   help="gaps longer than this count as idle, not work (default: 30)")
    p.add_argument("--ai-tool", action="append", metavar="NAME",
                   help="a tool whose time counts as AI, e.g. one that calls a model "
                        f"(repeatable; default: {', '.join(DEFAULT_AI_TOOLS)})")
    p.add_argument("--human-tool", action="append", metavar="NAME",
                   help="a tool that waits for your answer; its time counts as yours "
                        f"(repeatable; default: {', '.join(DEFAULT_HUMAN_TOOLS)})")
    p.add_argument("--top", type=int, default=8, help="tools to list by name (default: 8)")
    p.add_argument("--json", action="store_true", help="print the numbers as JSON")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = p.parse_args(argv)

    if args.idle <= 0:
        p.error("--idle must be more than 0 minutes")

    if args.paths:
        files = find_sessions(args.paths)
    elif args.all:
        files = find_sessions([DEFAULT_ROOT])
    else:
        latest = latest_session(DEFAULT_ROOT)
        files = [latest] if latest else []
    if not files:
        print("actually-ai: no session transcripts found.", file=sys.stderr)
        return 1

    ai_tools = tuple(DEFAULT_AI_TOOLS) + tuple(args.ai_tool or ())
    human_tools = tuple(DEFAULT_HUMAN_TOOLS) + tuple(args.human_tool or ())
    led = build([read_session(f) for f in files], idle_cap=timedelta(minutes=args.idle),
                ai_tools=ai_tools, human_tools=human_tools)

    if args.json:
        print(json.dumps(led.to_dict(), indent=2))
    else:
        sys.stdout.write(render(led, top=args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
