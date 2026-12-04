# actually-ai

How much of your coding agent was actually the AI?

`actually-ai` reads the session logs Claude Code keeps on your machine and splits the
time into three parts: the model working, ordinary code running (shell commands, file
edits, MCP tools, hooks), and you. It runs locally, needs nothing but Python, and never
prints a word of your prompts, the model's answers or the tools' inputs.

```
$ actually-ai --all
How much of this agent was actually AI   (198 sessions)

  The agent worked for 67h 50m. The model was 48% of that time and ordinary
  code 37%; 15% went to API errors and retries.

Time while the agent worked
  Model                    █████████████···············  47.1%   31h 57m
  Subagents (also AI)      ····························   1.2%   49m 32s
  Bash                     █████████···················  30.7%   20h 49m
  javascript_tool (mcp)    █···························   1.9%    1h 15m
  ...
  API errors, retrying     ████························  14.8%   10h 01m

Steps
  Model responses            9,050   (9,008,741 output tokens)
  Tool calls                10,810   (10,685 ran code, 22 started a subagent, 103 asked you)

Not counted above
  Waiting for you           51h 13m   (of which 5h 20m approving tools, 4h 23m answering its questions)
  Between turns             13h 11m   (scheduled or automatic prompts)
```

That is my own machine, on 4 December 2026. I build with Claude Code every day and call it an AI agent,
so I wanted to know how much of it is the AI. In my sessions the model is about half
of the time the agent works. A third is ordinary code, mostly shell commands. And for
every hour the agent works, I spend about three quarters of an hour reading, deciding,
approving and answering.

## Install

```bash
pipx install git+https://github.com/nihanbayrak/actually-ai
```

Or run it from a clone, with no install at all:

```bash
git clone https://github.com/nihanbayrak/actually-ai
cd actually-ai
PYTHONPATH=src python3 -m actually_ai
```

Python 3.10 or newer. No dependencies.

## Use

```bash
actually-ai                       # your most recent session
actually-ai --all                 # every session under ~/.claude/projects
actually-ai ~/.claude/projects/-Users-me-code          # one project
actually-ai path/to/session.jsonl other.jsonl          # specific sessions
actually-ai --json --all > me.json                     # numbers only, for your own charts
```

| Option | What it does |
|---|---|
| `--idle MINUTES` | Gaps longer than this count as idle and are left out (default 30). A laptop asleep in the middle of a build is not build time. |
| `--ai-tool NAME` | Count this tool's time as AI too, for example an MCP tool that calls a model. `Agent` and `Task` (subagents) always count. |
| `--human-tool NAME` | Count this tool's time as yours, for example an MCP tool that waits for your reply. `AskUserQuestion` and `ExitPlanMode` always count. |
| `--top N` | How many tools to list by name (default 8). |
| `--json` | Print the numbers as JSON instead of the report. |

Try it on the made-up session in [examples/](examples/): `actually-ai examples/sample-session.jsonl`.

## How it counts

A session log records when things finished, not when they started. So every gap
between two events is charged to the event that ended it:

| The gap ends with | It counts as |
|---|---|
| a model response (thinking, text or a tool call) | Model |
| a tool result | that tool, or Subagents for `Agent` and `Task` |
| a tool result you had to approve | You, approving |
| an `AskUserQuestion` or `ExitPlanMode` result | You, answering |
| a prompt you typed | You |
| a prompt you did not type (a scheduled task, a `/loop` tick) after the turn ended | Between turns, not counted |
| stop hooks | Hooks |
| an API error | API errors, retrying |
| anything longer than `--idle` | Idle, not counted |

The percentages are shares of the time the agent was working: Model, Subagents,
tools, hooks and API errors. Your time and idle time are shown below them, not mixed in.

## What it gets wrong

It is a stopwatch built from timestamps, so read the numbers as a good estimate.

- **Model time includes the network.** Time to first token, queueing and streaming
  all land in Model, because the log cannot tell them apart.
- **Parallel tool calls are split by finish order.** When the model starts two tools at
  once, the first to finish gets the time up to its result and the second gets the rest.
- **Approving a tool includes running it.** If you had to click allow, the whole gap
  until the result is yours, including the seconds the command then ran.
- **A subagent is one block of AI time.** What happened inside it (its own model and
  tool calls) is not broken down yet.
- **The log format is not a public API.** Claude Code can change it in any release. The
  parser skips what it does not understand and tells you how many lines it skipped.

## Privacy

Your session logs hold everything you and the agent wrote, so this tool is built to
touch as little of that as it can:

- It reads files on your machine and makes no network calls.
- It keeps only timestamps, record kinds, tool names and token counts. Prompt text,
  model output and tool inputs are never stored, so they cannot reach a report.
- The test suite puts a fake secret in a prompt, a tool input and a tool result, and
  fails if it shows up in the text or JSON report.

Tool names do appear in reports. The JSON report keeps full MCP tool names, which
include the server's name, so look over a report before you share it.

## Develop

```bash
python3 -m unittest discover -s tests -v
python3 examples/make_sample.py      # rebuilds the sample session
```

## License

MIT, see [LICENSE](LICENSE). Built with Claude Code.
