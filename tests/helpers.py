"""Build small synthetic transcripts in the shape Claude Code writes them."""

import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


class Transcript:
    def __init__(self):
        self.lines = []
        self.n = 0

    def _ts(self, at):
        return (T0 + timedelta(seconds=at)).isoformat().replace("+00:00", "Z")

    def _add(self, record):
        self.lines.append(json.dumps(record))
        return self

    def prompt(self, at, text="a prompt", meta=False, origin=None):
        rec = {"type": "user", "timestamp": self._ts(at),
               "message": {"role": "user", "content": text}}
        if meta:
            rec["isMeta"] = True
        if origin:
            rec["origin"] = {"kind": origin}
        return self._add(rec)

    def compact_summary(self, at):
        return self._add({"type": "user", "timestamp": self._ts(at), "isCompactSummary": True,
                          "message": {"role": "user", "content": "summary words"}})

    def model(self, at, msg_id, blocks=("text",), stop="tool_use", tokens=10,
              tool=None, tool_id=None, tool_input=None, sidechain=False):
        content = []
        for b in blocks:
            if b == "tool_use":
                content.append({"type": "tool_use", "id": tool_id, "name": tool,
                                "input": tool_input or {}})
            else:
                content.append({"type": b, b if b != "thinking" else "thinking": "model words"})
        return self._add({
            "type": "assistant", "timestamp": self._ts(at), "isSidechain": sidechain,
            "message": {"id": msg_id, "role": "assistant", "content": content,
                        "stop_reason": stop, "usage": {"output_tokens": tokens}},
        })

    def tool_call(self, at, msg_id, tool, tool_id, tool_input=None):
        return self.model(at, msg_id, blocks=("tool_use",), stop="tool_use",
                          tool=tool, tool_id=tool_id, tool_input=tool_input)

    def result(self, at, tool_id, approved_by="config", output="tool output",
               decision="accept", reason_type=None):
        permission = {"decision": decision, "source": approved_by}
        if reason_type:
            permission["reasonType"] = reason_type
        return self._add({
            "type": "user", "timestamp": self._ts(at),
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": tool_id, "content": output}]},
            "permissionDecision": permission,
        })

    def system(self, at, subtype):
        return self._add({"type": "system", "subtype": subtype, "timestamp": self._ts(at)})

    def hook(self, at):
        return self._add({"type": "system", "subtype": "stop_hook_summary",
                          "timestamp": self._ts(at)})

    def api_error(self, at):
        return self._add({"type": "system", "subtype": "api_error", "timestamp": self._ts(at)})

    def raw(self, line):
        self.lines.append(line)
        return self

    def write(self, folder=None) -> Path:
        folder = Path(folder or tempfile.mkdtemp())
        self.n += 1
        path = folder / f"session-{id(self)}-{self.n}.jsonl"
        path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        return path
