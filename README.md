# actually-ai

See where your coding agent's time goes, and how often it needs you.

`actually-ai` reads the session logs Claude Code keeps on your machine and gives an
estimated breakdown of elapsed session time: the model working, ordinary code running
(shell commands, file edits, MCP tools, hooks), and the agent waiting on you. It also
counts the messages you typed, the tool calls you approved or rejected and the questions
you answered. It runs locally, needs nothing but Python, and
never prints a word of your prompts, the model's answers or the tools' inputs.

```
$ actually-ai --all
Where this agent's time went   (204 sessions)

  The agent was busy for about 58h 44m. Of that time, the model and its
  subagents took 57% and ordinary code 43%. Estimated from log timestamps.

Time while the agent worked
  Model                    ███████████████·············  55.1%   32h 23m
  Subagents                ····························   1.4%   49m 32s
  Bash                     ██████████··················  35.7%   21h 00m
  javascript_tool (mcp)    █···························   2.2%    1h 15m
  ...
  API errors, retrying     ····························   0.2%    5m 23s

Your interactions
  767 messages typed, 139 tool calls approved, 103 questions or plans answered

Steps
  Model responses            9,223   (9,215,160 output tokens)
  Tool calls                11,057   (10,932 ran code, 22 started a subagent, 103 asked you)

Not counted above
  Waiting on you            44h 39m   (of which 5h 15m deciding on tool calls, 4h 23m answering its questions)
  Between turns             19h 24m   (background tasks, scheduled prompts)
```

That is my own machine, on 4 December 2026. I build with Claude Code every day and
wanted to see what an "AI agent" session is actually made of. In my sessions the model
takes more than half of the time the agent is busy, and ordinary code, mostly shell
commands, about two fifths. For every hour the agent was busy, it sat waiting on me for
about 45 minutes. That is time until my next message, not time I spent actively working.
A tenth of that waiting was me deciding whether to allow tool calls.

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
| a tool result you had to approve or reject | You, deciding |
| an `AskUserQuestion` or `ExitPlanMode` result | You, answering |
| a prompt you typed | You |
| a notice that a background task finished or a scheduled task is due | Between turns, not counted |
| another prompt you did not type (a `/loop` tick, for example) after the turn ended | Between turns, not counted |
| stop hooks | Hooks |
| an API error, no more than 5 minutes after the event before it | API errors, retrying |
| compaction or other housekeeping during a turn | Housekeeping |
| anything longer than `--idle`, or longer than 5 minutes when it ends in an API error | Idle, not counted |

The percentages are shares of the time the agent was working: Model, Subagents,
tools, hooks, API errors and housekeeping. Your time and idle time are shown below them, not mixed in.
A housekeeping note written between turns is passed over, so it does not cut your wait in two.

Retries are seconds apart. In my logs the long gaps before an API error were mostly
dropped streams about a quarter of an hour apart, and the two I could compare with my
Mac's power log were almost entirely sleep.

Claude Code also writes records that look like yours. Task notices, compaction
summaries, interrupt notices and the output of local commands are not counted as
messages, and a permission decision made by a saved rule is not counted as yours.
Compaction summaries are left out of the timing too, because their timestamps can be
hours old.

The counts under "Your interactions" are what the log recorded. A message that starts a
new task and a message that fixes the agent's mistake look the same, so the total is not
the number of times the agent needed rescuing.

## What it gets wrong

It is a stopwatch built from timestamps, so read the numbers as a good estimate.

- **Model time includes the network.** Time to first token, queueing and streaming
  all land in Model, because the log cannot tell them apart.
- **Sleep can still look like work.** A laptop that sleeps in the middle of a model
  response or a tool call adds that time to it, up to `--idle`.
- **Messages you send while the agent is working are mostly missing.** Claude Code logs
  them as queued attachments, which are not read. In my logs that was about 50 messages.
- **Some approvals may not be new clicks.** In desktop and SDK sessions, a call allowed
  by an earlier yes for the whole session can still be labelled as your decision.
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
  report says how many lines were not readable JSON and how many message or system
  records had no readable time. Only message and system records are timed; every other
  record type is passed over, and `--json` lists them by type under `ignored_records`.
  A system record with an unfamiliar subtype counts as Housekeeping. A renamed field
  inside a record would not be noticed.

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
- [cc-timeline](https://github.com/tomclassless/cc-timeline) is the closest one I know:
  also standard library only, a very similar split, plus a look inside subagents, weekly
  and per-project summaries and an HTML timeline.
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
