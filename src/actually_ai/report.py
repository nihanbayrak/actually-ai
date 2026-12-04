"""Plain-text report for a terminal."""

from __future__ import annotations

import textwrap

from .ledger import Ledger

BAR = 28


def _dur(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def _bar(fraction: float) -> str:
    filled = int(round(fraction * BAR))
    return "█" * filled + "·" * (BAR - filled)


def _tool_label(name: str) -> str:
    # mcp__server__tool_name -> "tool_name (mcp)"
    if name.startswith("mcp__") and name.count("__") >= 2:
        name = name.rsplit("__", 1)[1] + " (mcp)"
    return name


def _row(label: str, seconds: float, led: Ledger) -> str:
    f = led.share(seconds)
    if len(label) > 24:
        label = label[:23] + "…"
    return f"  {label:<24} {_bar(f)} {f * 100:5.1f}%  {_dur(seconds):>8}"


def _call_kinds(led: Ledger) -> str:
    parts = [f"{led.code_tool_calls:,} ran code"]
    if led.ai_tool_calls:
        parts.append(f"{led.ai_tool_calls:,} started a subagent")
    if led.human_tool_calls:
        parts.append(f"{led.human_tool_calls:,} asked you")
    return f"({', '.join(parts)})"


def _of_which(led: Ledger) -> str:
    parts = []
    if led.approving_s >= 0.5:
        parts.append(f"{_dur(led.approving_s)} deciding on tool calls")
    if led.answering_s >= 0.5:
        parts.append(f"{_dur(led.answering_s)} answering its questions")
    return f"   (of which {', '.join(parts)})" if parts else ""


def _headline(led: Ledger) -> str:
    pct = lambda secs: f"{led.share(secs) * 100:.0f}%"  # noqa: E731
    model = "the model and its subagents" if led.subagent_s >= 0.5 else "the model"
    parts = [f"{model} took {pct(led.ai_s)}", f"ordinary code {pct(led.code_s)}"]
    if led.share(led.api_error_s) >= 0.01:
        parts.append(f"API errors and retries {pct(led.api_error_s)}")
    if led.share(led.other_s) >= 0.01:
        parts.append(f"housekeeping such as compaction {pct(led.other_s)}")
    listed = ", ".join(parts[:-1]) + " and " + parts[-1]
    return (f"The agent was busy for about {_dur(led.busy_s)}. Of that time, {listed}. "
            "Estimated from log timestamps.")


def render(led: Ledger, top: int = 8) -> str:
    if not led.busy_s:
        return "No agent activity found. Is this a Claude Code session transcript?\n"

    lines = [
        f"Where this agent's time went   "
        f"({led.sessions} session{'s' if led.sessions != 1 else ''})",
        "",
        *textwrap.wrap(_headline(led), 76, initial_indent="  ", subsequent_indent="  "),
        "",
        "Time while the agent worked",
        _row("Model", led.model_s, led),
    ]
    if led.subagent_s:
        lines.append(_row("Subagents", led.subagent_s, led))
    tools = sorted(((n, s) for n, s in led.tool_s.items() if s >= 0.5), key=lambda kv: -kv[1])
    for name, secs in tools[:top]:
        lines.append(_row(_tool_label(name), secs, led))
    rest = sum(secs for _, secs in tools[top:])
    if rest:
        lines.append(_row(f"{len(tools) - top} more tools", rest, led))
    if led.hook_s >= 0.5:
        lines.append(_row("Hooks", led.hook_s, led))
    if led.api_error_s >= 0.5:
        lines.append(_row("API errors, retrying", led.api_error_s, led))
    if led.other_s >= 0.5:
        lines.append(_row("Housekeeping", led.other_s, led))

    rejected = f"{led.rejections:,} rejected, " if led.rejections else ""
    lines += [
        "",
        "Your interactions",
        f"  {led.prompts:,} message{'s' if led.prompts != 1 else ''} typed, "
        f"{led.approvals:,} tool call{'s' if led.approvals != 1 else ''} approved, "
        + rejected +
        f"{led.answers:,} question{'s' if led.answers != 1 else ''} or plan{'s' if led.answers != 1 else ''} answered",
        "",
        "Steps",
        f"  Model responses          {led.model_steps:>7,}   ({led.output_tokens:,} output tokens)",
        f"  Tool calls               {sum(led.tool_calls.values()):>7,}   " + _call_kinds(led),
        "",
        "Not counted above",
        f"  Waiting on you           {_dur(led.you_s):>8}"
        + _of_which(led),
        f"  Between turns            {_dur(led.between_turns_s):>8}   (background tasks, scheduled prompts)",
        f"  Idle gaps                {_dur(led.idle_s):>8}",
    ]
    if led.skipped_lines:
        lines.append(f"\n  {led.skipped_lines} unreadable line(s) skipped.")
    if led.undated_records:
        lines.append(f"\n  {led.undated_records} message or system record(s) without a readable time "
                     "left out.")
    return "\n".join(lines) + "\n"
