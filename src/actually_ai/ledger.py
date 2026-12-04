"""Charge every gap between two events to whatever ended it.

A transcript only records when things finished. So the time before a model step is
model time, the time before a tool result is that tool's time, and the time before
your prompt is your time. Gaps longer than the idle cap are counted as idle and kept
out of every share: a laptop asleep in the middle of a build is not build time. Before
an API error the limit is five minutes, because a retry wait is short and a long one is
usually a request that stalled while the machine slept.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from .parse import (API_ERROR, HOOK, MODEL, NOTICE, OTHER, PROMPT, TOOL, TRIGGER,
                    Event, Session)

# A longer gap than this before an API error is idle, not retrying.
API_ERROR_CAP_S = 300.0

# Tools that are themselves a model at work. Their time counts as AI, not as code.
DEFAULT_AI_TOOLS = ("Agent", "Task")
# Tools that wait for you to answer. Their time is yours, not the agent's.
DEFAULT_HUMAN_TOOLS = ("AskUserQuestion", "ExitPlanMode")


@dataclass
class Ledger:
    sessions: int = 0
    model_s: float = 0.0
    subagent_s: float = 0.0
    tool_s: dict = field(default_factory=dict)       # tool name -> seconds
    hook_s: float = 0.0
    you_s: float = 0.0
    approving_s: float = 0.0     # part of you_s: waiting for you to allow or reject a tool
    answering_s: float = 0.0     # part of you_s: answering the agent's questions
    between_turns_s: float = 0.0  # waiting for a background task or a prompt you did not type
    prompts: int = 0             # messages you typed
    approvals: int = 0           # tool calls you allowed
    rejections: int = 0          # tool calls you rejected
    answers: int = 0             # questions or plans the agent put to you
    api_error_s: float = 0.0
    other_s: float = 0.0
    idle_s: float = 0.0
    model_steps: int = 0
    output_tokens: int = 0
    tool_calls: dict = field(default_factory=dict)   # tool name -> calls
    ai_tools: tuple = DEFAULT_AI_TOOLS
    human_tools: tuple = DEFAULT_HUMAN_TOOLS
    skipped_lines: int = 0
    undated_records: int = 0
    ignored_records: dict = field(default_factory=dict)  # record type -> count

    # Rollups ---------------------------------------------------------------
    @property
    def code_s(self) -> float:
        """Ordinary code: tools that are not a model, plus hooks."""
        return sum(self.tool_s.values()) + self.hook_s

    @property
    def ai_s(self) -> float:
        return self.model_s + self.subagent_s

    @property
    def busy_s(self) -> float:
        """Time the agent was working, whoever did the work."""
        return self.ai_s + self.code_s + self.api_error_s + self.other_s

    def share(self, seconds: float) -> float:
        return seconds / self.busy_s if self.busy_s else 0.0

    @property
    def ai_tool_calls(self) -> int:
        return sum(n for name, n in self.tool_calls.items() if name in self.ai_tools)

    @property
    def code_tool_calls(self) -> int:
        return sum(n for name, n in self.tool_calls.items()
                   if name not in self.ai_tools and name not in self.human_tools)

    @property
    def human_tool_calls(self) -> int:
        return sum(n for name, n in self.tool_calls.items() if name in self.human_tools)

    def to_dict(self) -> dict:
        r = lambda x: round(x, 1)  # noqa: E731
        return {
            "sessions": self.sessions,
            "seconds": {
                "busy": r(self.busy_s),
                "model": r(self.model_s),
                "subagents": r(self.subagent_s),
                "code": r(self.code_s),
                "tools": {k: r(v) for k, v in sorted(self.tool_s.items(), key=lambda kv: -kv[1])},
                "hooks": r(self.hook_s),
                "api_errors": r(self.api_error_s),
                "other": r(self.other_s),
                "you": r(self.you_s),
                "approving": r(self.approving_s),
                "answering": r(self.answering_s),
                "between_turns": r(self.between_turns_s),
                "idle": r(self.idle_s),
            },
            "share_of_busy": {
                "ai": round(self.share(self.ai_s), 4),
                "code": round(self.share(self.code_s), 4),
                "api_errors": round(self.share(self.api_error_s), 4),
                "other": round(self.share(self.other_s), 4),
            },
            "steps": {
                "model": self.model_steps,
                "tool_calls": dict(sorted(self.tool_calls.items(), key=lambda kv: -kv[1])),
                "ai_tool_calls": self.ai_tool_calls,
                "code_tool_calls": self.code_tool_calls,
                "human_tool_calls": self.human_tool_calls,
            },
            "interactions": {
                "prompts": self.prompts,
                "approvals": self.approvals,
                "rejections": self.rejections,
                "answers": self.answers,
            },
            "output_tokens": self.output_tokens,
            "ai_tools": list(self.ai_tools),
            "human_tools": list(self.human_tools),
            "skipped_lines": self.skipped_lines,
            "undated_records": self.undated_records,
            "ignored_records": dict(sorted(self.ignored_records.items(), key=lambda kv: -kv[1])),
        }


def build(sessions: list, idle_cap: timedelta = timedelta(minutes=30),
          ai_tools: tuple = DEFAULT_AI_TOOLS,
          human_tools: tuple = DEFAULT_HUMAN_TOOLS) -> Ledger:
    led = Ledger(ai_tools=tuple(ai_tools), human_tools=tuple(human_tools))
    cap = idle_cap.total_seconds()
    for s in sessions:
        _add(led, s, cap)
    return led


def _add(led: Ledger, session: Session, cap: float) -> None:
    led.sessions += 1
    led.skipped_lines += session.skipped_lines
    led.undated_records += session.undated_records
    for name, n in session.ignored_records.items():
        led.ignored_records[name] = led.ignored_records.get(name, 0) + n
    for name, n in session.tool_calls.items():
        led.tool_calls[name] = led.tool_calls.get(name, 0) + n

    tokens_by_message: dict = {}
    anonymous_steps = 0
    for e in session.events:
        if e.kind == MODEL:
            if e.message_id:
                # One response is logged once per content block; keep the largest count.
                tokens_by_message[e.message_id] = max(
                    tokens_by_message.get(e.message_id, 0), e.output_tokens)
            else:
                anonymous_steps += 1
                led.output_tokens += e.output_tokens
    for e in session.events:
        if e.kind == PROMPT and e.typed:
            led.prompts += 1
        elif e.kind == TOOL and e.tool in led.human_tools:
            led.answers += 1
        elif e.kind == TOOL and e.approved_by_user:
            led.approvals += 1
        elif e.kind == TOOL and e.rejected_by_user:
            led.rejections += 1
    led.model_steps += len(tokens_by_message) + anonymous_steps
    led.output_tokens += sum(tokens_by_message.values())

    prev = None
    turn_open = False   # is the agent in the middle of a turn?
    for cur in session.events:
        if cur.kind == TRIGGER and turn_open:
            continue   # a reminder injected mid-turn, not the start of a new turn
        if cur.kind == OTHER and not turn_open:
            continue   # a note written between turns; it must not cut your wait in two
        if prev is not None:
            _charge(led, prev, cur, turn_open, cap)
        turn_open = _turn_open_after(cur, turn_open)
        prev = cur


def _turn_open_after(e: Event, was_open: bool) -> bool:
    if e.kind == MODEL:
        return not e.ends_turn
    if e.kind == HOOK:
        return False   # stop hooks run once a turn is over
    if e.kind in (PROMPT, TRIGGER, NOTICE, TOOL):
        return True
    return was_open    # API errors and housekeeping happen inside a turn


def _charge(led: Ledger, prev: Event, cur: Event, turn_open: bool, cap: float) -> None:
    gap = (cur.ts - prev.ts).total_seconds()
    if gap <= 0:
        return
    if gap > cap or (cur.kind == API_ERROR and gap > API_ERROR_CAP_S):
        led.idle_s += gap
    elif cur.kind == PROMPT:
        led.you_s += gap
    elif cur.kind == NOTICE:
        led.between_turns_s += gap
    elif cur.kind == HOOK:
        led.hook_s += gap
    elif not turn_open and not (cur.kind == MODEL and cur.message_id
                                and cur.message_id == prev.message_id):
        # Nothing was running. The agent sat between turns until something other
        # than you (a scheduled prompt, a loop tick) started the next one. The one
        # exception is the rest of the response that just ended the turn.
        led.between_turns_s += gap
    elif cur.kind == MODEL:
        led.model_s += gap
    elif cur.kind == TOOL:
        if cur.tool in led.human_tools:
            led.you_s += gap
            led.answering_s += gap
        elif cur.approved_by_user or cur.rejected_by_user:
            led.you_s += gap
            led.approving_s += gap
        elif cur.tool in led.ai_tools:
            led.subagent_s += gap
        else:
            led.tool_s[cur.tool] = led.tool_s.get(cur.tool, 0.0) + gap
    elif cur.kind == API_ERROR:
        led.api_error_s += gap
    else:
        led.other_s += gap
