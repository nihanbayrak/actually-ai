# actually-ai

See where your coding agent's time goes, and how often it needs you.

`actually-ai` reads the session logs Claude Code keeps on your machine and gives an
estimated breakdown of elapsed session time: the model working, ordinary code running
(shell commands, file edits, MCP tools, hooks), and the agent waiting on you. It also
counts how often you had to step in. It runs locally, needs nothing but Python, and
never prints a word of your prompts, the model's answers or the tools' inputs.

```
$ actually-ai --all
Where this agent's time went   (201 sessions)

  The agent was busy for about 67h 56m. Of that time, the model and its
  subagents took 48%, ordinary code 37% and API errors and retries 15%.
  Estimated from log timestamps.

Time while the agent worked
  Model                    █████████████···············  47.2%   32h 02m
  Subagents                ····························   1.2%   49m 32s
  Bash                     █████████···················  30.7%   20h 51m
  javascript_tool (mcp)    █···························   1.9%    1h 15m
  ...
  API errors, retrying     ████························  14.8%   10h 02m

You stepped in
  1,116 messages typed, 234 tool calls approved, 103 questions or plans answered

Steps
  Model responses            9,090   (9,042,119 output tokens)
  Tool calls                10,863   (10,738 ran code, 22 started a subagent, 103 asked you)

Not counted above
  Waiting on you            51h 20m   (of which 5h 23m approving tools, 4h 23m answering its questions)
  Between turns             13h 11m   (scheduled or automatic prompts)
```

That is my own machine, on 4 December 2026. I build with Claude Code every day and
wanted to see what an "AI agent" session is actually made of. In my sessions the model
takes about half of the time the agent is busy, and ordinary code, mostly shell
commands, about a third. For every hour the agent was busy, it sat waiting on me for
about 45 minutes. That is time until my next message, not time I spent actively working.
A tenth of that waiting was me approving tool calls.

## What the percentage is not

Elapsed model time is not the AI's share of the work. If the model takes 5 seconds to
find the right fix and the tests then run for 55 seconds, the report says 8% model, and
the fix was still the model's. A faster model makes the model's share smaller while the
result gets better. So no direction of the percentage is good or bad on its own. Read it
as where the time went, then look at the tools and the interruptions: those are the
parts you can change.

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
| compaction or other housekeeping | Housekeeping |
| anything longer than `--idle` | Idle, not counted |

The percentages are shares of the time the agent was working: Model, Subagents,
tools, hooks, API errors and housekeeping. Your time and idle time are shown below them, not mixed in.

## What it gets wrong

It is a stopwatch built from timestamps, so read the numbers as a good estimate.

- **Model time includes the network.** Time to first token, queueing and streaming
  all land in Model, because the log cannot tell them apart.
- **Parallel tool calls are split by finish order.** When the model starts two tools at
  once, the first to finish gets the time up to its result and the second gets the rest.
- **Approving a tool includes running it.** If you had to click allow, the whole gap
  until the result is yours, including the seconds the command then ran.
- **A subagent is one block of time.** It is charged to the model, but inside it the
  subagent runs its own tools too. Moving a shell command into a subagent moves its
  time from code to model without changing the work. Its own log is not broken down yet.
- **Your time is a gap, not attention.** Waiting on you is the time until your next
  message or approval. Whether you were reading the answer or making coffee, the log
  cannot tell.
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

## Related tools

- [ccusage](https://github.com/ccusage/ccusage) reports token use and estimated cost
  from the same logs.
- [cctime](https://github.com/dioptx/cctime) also splits session time and adds a live
  dashboard, cost tracking and stuck-loop detection. If you want a dashboard, use it.
- Claude Code can export its own telemetry through OpenTelemetry, which records timings
  directly instead of inferring them from the log.

`actually-ai` stays small on purpose: one read-only pass, no dependencies, and rules
simple enough to check a number by hand.

## Next

- Compare two runs, so you can change something in your setup and see if it helped.
- Check these estimates against Claude Code's OpenTelemetry timings on a few sessions,
  and publish how far apart they are.

## Develop

```bash
python3 -m unittest discover -s tests -v
python3 examples/make_sample.py      # rebuilds the sample session
```

## License

MIT, see [LICENSE](LICENSE). Built with Claude Code.
