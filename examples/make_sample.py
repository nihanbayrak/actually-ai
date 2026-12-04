"""Write examples/sample-session.jsonl: a made-up session, no real data.

One task: you ask for a fix, the model reads two files, edits one, runs the
tests (you approve that), sends a subagent to check the docs, and answers.
Then you ask a follow-up, and later a scheduled prompt wakes the agent.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from helpers import Transcript  # noqa: E402

t = (Transcript()
     .prompt(0, "fix the failing date parser test")
     .model(6, "m1", blocks=("thinking",), stop="tool_use", tokens=180)
     .tool_call(7, "m1", "Read", "r1").result(7.2, "r1")
     .tool_call(11, "m2", "Read", "r2").result(11.1, "r2")
     .tool_call(24, "m3", "Edit", "e1").result(24.3, "e1")
     .tool_call(27, "m4", "Bash", "b1").result(41, "b1", approved_by="user_temporary")
     .tool_call(45, "m5", "Bash", "b2").result(83, "b2")
     .tool_call(49 + 40, "m6", "Agent", "a1").result(89 + 95, "a1")
     .model(196, "m7", stop="end_turn", tokens=420)
     .hook(196.4)
     .prompt(256, "does it handle time zones too?")
     .tool_call(263, "m8", "Grep", "g1").result(263.4, "g1")
     .model(275, "m9", stop="end_turn", tokens=260)
     .hook(275.3)
     .prompt(1475, "scheduled check", meta=True)
     .tool_call(1482, "m10", "Bash", "b3").result(1486, "b3")
     .model(1490, "m11", stop="end_turn", tokens=90)
     .hook(1490.2))

out = Path(__file__).with_name("sample-session.jsonl")
out.write_text("\n".join(t.lines) + "\n", encoding="utf-8")
print(out)
