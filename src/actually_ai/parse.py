"""Read Claude Code session transcripts (JSONL) into a flat list of timed events.

Only timestamps, record kinds, tool names and token counts are kept. Prompt text,
model output and tool inputs are never stored, so nothing private can leak into a
report.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator, Optional

# Kinds of event. A gap between two events is charged to the kind that ends it.
PROMPT = "prompt"          # you typed something
TRIGGER = "trigger"        # a prompt you did not type: a scheduled task, a /loop tick
NOTICE = "notice"          # a background task finished or a scheduled task is due
MODEL = "model"            # the model finished a step (thinking, text or a tool call)
TOOL = "tool"              # a tool returned its result
HOOK = "hook"              # hooks ran at the end of a turn
API_ERROR = "api_error"    # the API failed and Claude Code retried
OTHER = "other"            # compaction and other housekeeping

# User records that start like this were written by Claude Code, not typed by you.
NOT_TYPED = ("[Request interrupted by user", "<local-command-stdout>")


@dataclass(frozen=True)
class Event:
    ts: datetime
    kind: str
    typed: bool = True                  # PROMPT events: False if Claude Code wrote it
    tool: Optional[str] = None          # TOOL events: which tool
    approved_by_user: bool = False      # TOOL events: you clicked allow
    rejected_by_user: bool = False      # TOOL events: you said no
    message_id: Optional[str] = None    # MODEL events: one model response
    output_tokens: int = 0              # MODEL events: tokens that response wrote
    ends_turn: bool = False             # MODEL events: the model handed back control


@dataclass
class Session:
    path: Path
    events: list
    tool_calls: dict       # tool name -> calls the model made
    skipped_lines: int = 0     # not readable as a JSON object
    undated_records: int = 0   # message or system records without a readable time
    ignored_records: dict = field(default_factory=dict)  # other record type -> count


def _ts(value) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _blocks(message) -> list:
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _origin(record: dict) -> Optional[str]:
    origin = record.get("origin")
    return origin.get("kind") if isinstance(origin, dict) else None


def _typed(record: dict) -> bool:
    """Whether a prompt record is something you typed. Its text is only checked for a
    fixed opening and is not kept."""
    if _origin(record) == "human":
        return True
    message = record.get("message")
    text = message.get("content") if isinstance(message, dict) else None
    if not isinstance(text, str):
        text = next((b.get("text") for b in _blocks(message) if b.get("type") == "text"), "")
    return not str(text).startswith(NOT_TYPED)


def _your_decision(record: dict) -> Optional[str]:
    """"accept" or "reject" when you decided on a tool call yourself, else None.
    Decisions made by settings, rules or hooks are not yours, even when a saved rule
    that matched is labelled as the user's."""
    decision = record.get("permissionDecision")
    if not isinstance(decision, dict) or decision.get("reasonType") == "rule":
        return None
    source = decision.get("source")
    if not (isinstance(source, str) and source.startswith("user")):
        return None
    verdict = decision.get("decision")
    return verdict if verdict in ("accept", "reject") else None


def _records(path: Path) -> Iterator[Optional[dict]]:
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                yield None
                continue
            yield record if isinstance(record, dict) else None


def read_session(path: Path) -> Session:
    """Parse one transcript. Subagent records (sidechains) are left out; the main
    thread sees a subagent as one long call to the Agent or Task tool."""
    events: list = []
    tool_names: dict = {}   # tool_use id -> tool name
    tool_calls: dict = {}
    skipped = 0
    undated = 0
    ignored: dict = {}

    for record in _records(path):
        if record is None:
            skipped += 1
            continue
        if record.get("isSidechain"):
            continue
        ts = _ts(record.get("timestamp"))
        kind = record.get("type")
        message = record.get("message")

        if kind not in ("assistant", "user", "system"):
            name = kind if isinstance(kind, str) and kind else "unknown"
            ignored[name] = ignored.get(name, 0) + 1
        elif ts is None:
            undated += 1

        elif kind == "assistant":
            for block in _blocks(message):
                if block.get("type") == "tool_use":
                    name = str(block.get("name") or "unknown")
                    if block.get("id"):
                        tool_names[block["id"]] = name
                    tool_calls[name] = tool_calls.get(name, 0) + 1
            usage = message.get("usage") if isinstance(message, dict) else None
            out = usage.get("output_tokens") if isinstance(usage, dict) else 0
            stop = message.get("stop_reason") if isinstance(message, dict) else None
            events.append(Event(
                ts, MODEL,
                message_id=message.get("id") if isinstance(message, dict) else None,
                output_tokens=out if isinstance(out, int) else 0,
                ends_turn=stop == "end_turn",
            ))

        elif kind == "user":
            results = [b for b in _blocks(message) if b.get("type") == "tool_result"]
            if record.get("isCompactSummary"):
                # Written by compaction, sometimes with a time hours in the past.
                continue
            elif record.get("isMeta"):
                # Injected by Claude Code rather than typed: scheduled prompts,
                # reminders, command output. The ledger decides if it starts a turn.
                if not results:
                    events.append(Event(ts, TRIGGER))
            elif results:
                name = tool_names.get(results[0].get("tool_use_id"), "unknown")
                verdict = _your_decision(record)
                events.append(Event(ts, TOOL, tool=name,
                                    approved_by_user=verdict == "accept",
                                    rejected_by_user=verdict == "reject"))
            elif _origin(record) == "task-notification":
                events.append(Event(ts, NOTICE))
            else:
                events.append(Event(ts, PROMPT, typed=_typed(record)))

        else:
            subtype = record.get("subtype")
            if subtype == "stop_hook_summary":
                events.append(Event(ts, HOOK))
            elif subtype == "api_error":
                events.append(Event(ts, API_ERROR))
            else:
                events.append(Event(ts, OTHER))

    events.sort(key=lambda e: e.ts)
    return Session(path, events, tool_calls, skipped, undated, ignored)


def find_sessions(paths: Iterable[Path]) -> list:
    """Expand files and directories into transcript files. A directory yields the
    .jsonl files in it and in its direct subfolders (one per project under
    ~/.claude/projects), never the subagents/ folders."""
    found: list = []
    for p in paths:
        p = p.expanduser()
        if p.is_file():
            found.append(p)
        elif p.is_dir():
            for f in sorted(p.glob("*.jsonl")) + sorted(p.glob("*/*.jsonl")):
                if "subagents" not in f.parts:
                    found.append(f)
    return found


def latest_session(root: Path) -> Optional[Path]:
    files = find_sessions([root])
    return max(files, key=lambda f: f.stat().st_mtime) if files else None
