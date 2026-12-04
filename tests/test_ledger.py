import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from actually_ai.cli import main  # noqa: E402
from actually_ai.ledger import build  # noqa: E402
from actually_ai.parse import find_sessions, read_session  # noqa: E402
from actually_ai.report import render  # noqa: E402
from helpers import Transcript  # noqa: E402


def ledger(t: Transcript, **kw):
    return build([read_session(t.write())], **kw)


def one_turn() -> Transcript:
    """You ask, the model thinks 4 s, runs Bash for 10 s, answers 2 s later."""
    return (Transcript()
            .prompt(0)
            .tool_call(4, "m1", "Bash", "t1")
            .result(14, "t1")
            .model(16, "m2", stop="end_turn")
            .hook(17))


class TimeSplit(unittest.TestCase):
    def test_each_gap_goes_to_what_ended_it(self):
        led = ledger(one_turn())
        self.assertEqual(led.model_s, 6)
        self.assertEqual(led.tool_s, {"Bash": 10})
        self.assertEqual(led.hook_s, 1)
        self.assertEqual(led.busy_s, 17)
        self.assertAlmostEqual(led.share(led.ai_s), 6 / 17)

    def test_your_next_prompt_is_your_time(self):
        led = ledger(one_turn().prompt(77).model(80, "m3", stop="end_turn"))
        self.assertEqual(led.you_s, 60)
        self.assertEqual(led.model_s, 9)

    def test_a_scheduled_prompt_after_the_turn_is_not_model_time(self):
        # The turn ends at 17 s; a loop tick arrives 20 minutes later.
        t = one_turn().prompt(1217, "tick", meta=True).model(1220, "m3", stop="end_turn")
        led = ledger(t)
        self.assertEqual(led.between_turns_s, 1200)
        self.assertEqual(led.model_s, 9)
        self.assertEqual(led.you_s, 0)

    def test_a_reminder_injected_mid_turn_does_not_split_model_time(self):
        t = (Transcript().prompt(0).prompt(1, "reminder", meta=True)
             .model(5, "m1", stop="end_turn"))
        led = ledger(t)
        self.assertEqual(led.model_s, 5)
        self.assertEqual(led.between_turns_s, 0)

    def test_the_rest_of_a_turn_ending_response_is_still_model_time(self):
        t = (Transcript().prompt(0)
             .model(4, "m1", blocks=("thinking",), stop="end_turn")
             .model(6, "m1", blocks=("text",), stop="end_turn"))
        led = ledger(t)
        self.assertEqual(led.model_s, 6)
        self.assertEqual(led.between_turns_s, 0)

    def test_long_gaps_are_idle_and_left_out(self):
        t = Transcript().prompt(0).tool_call(2, "m1", "Bash", "t1").result(4000, "t1")
        led = ledger(t, idle_cap=timedelta(minutes=30))
        self.assertEqual(led.idle_s, 3998)
        self.assertEqual(led.tool_s, {})
        led = ledger(t, idle_cap=timedelta(hours=2))
        self.assertEqual(led.tool_s, {"Bash": 3998})

    def test_approving_a_tool_is_your_time(self):
        t = (Transcript().prompt(0).tool_call(2, "m1", "Bash", "t1")
             .result(32, "t1", approved_by="user_temporary"))
        led = ledger(t)
        self.assertEqual(led.you_s, 30)
        self.assertEqual(led.approving_s, 30)
        self.assertEqual(led.tool_s, {})

    def test_rejecting_a_tool_is_your_time_but_not_an_approval(self):
        t = (Transcript().prompt(0).tool_call(2, "m1", "Bash", "t1")
             .result(32, "t1", approved_by="user_reject", decision="reject"))
        led = ledger(t)
        self.assertEqual((led.approvals, led.rejections), (0, 1))
        self.assertEqual(led.approving_s, 30)
        self.assertEqual(led.tool_s, {})

    def test_a_rejection_by_a_rule_or_hook_is_not_yours(self):
        t = (Transcript().prompt(0).tool_call(2, "m1", "Bash", "t1")
             .result(3, "t1", approved_by="hook", decision="reject"))
        led = ledger(t)
        self.assertEqual((led.approvals, led.rejections, led.you_s), (0, 0, 0))

    def test_housekeeping_written_after_a_turn_does_not_cut_into_your_time(self):
        t = (one_turn().system(317, "away_summary").prompt(417)
             .model(420, "m3", stop="end_turn"))
        led = ledger(t)
        self.assertEqual(led.you_s, 400)
        self.assertEqual(led.between_turns_s, 0)
        self.assertEqual(led.other_s, 0)

    def test_answering_a_question_is_your_time(self):
        t = (Transcript().prompt(0).tool_call(2, "m1", "AskUserQuestion", "q1")
             .result(62, "q1"))
        led = ledger(t)
        self.assertEqual(led.answering_s, 60)
        self.assertEqual(led.you_s, 60)
        self.assertEqual(led.human_tool_calls, 1)
        self.assertEqual(led.code_tool_calls, 0)

    def test_a_subagent_counts_as_ai(self):
        t = Transcript().prompt(0).tool_call(2, "m1", "Agent", "a1").result(122, "a1")
        led = ledger(t)
        self.assertEqual(led.subagent_s, 120)
        self.assertEqual(led.ai_s, 122)
        self.assertEqual(led.ai_tool_calls, 1)

    def test_extra_ai_and_human_tools_can_be_named(self):
        t = (Transcript().prompt(0).tool_call(2, "m1", "WebSearch", "w1").result(12, "w1")
             .tool_call(13, "m2", "mcp__chat__ask", "c1").result(43, "c1"))
        led = ledger(t, ai_tools=("Agent", "WebSearch"), human_tools=("mcp__chat__ask",))
        self.assertEqual(led.subagent_s, 10)
        self.assertEqual(led.answering_s, 30)

    def test_api_errors_are_their_own_bucket(self):
        t = (Transcript().prompt(0).api_error(20).api_error(50)
             .model(60, "m1", stop="end_turn"))
        led = ledger(t)
        self.assertEqual(led.api_error_s, 50)
        self.assertEqual(led.model_s, 10)

    def test_a_long_wait_before_an_api_error_is_idle_not_retrying(self):
        # A sleeping laptop logs a dropped stream each time it briefly wakes up.
        t = (Transcript().prompt(0).api_error(900).api_error(1800)
             .model(1810, "m1", stop="end_turn"))
        led = ledger(t)
        self.assertEqual(led.api_error_s, 0)
        self.assertEqual(led.idle_s, 1800)
        self.assertEqual(led.model_s, 10)

    def test_five_minutes_before_an_api_error_still_counts_as_retrying(self):
        led = ledger(Transcript().prompt(0).api_error(300))
        self.assertEqual((led.api_error_s, led.idle_s), (300, 0))

    def test_a_shorter_idle_cap_also_applies_before_an_api_error(self):
        led = ledger(Transcript().prompt(0).api_error(120), idle_cap=timedelta(minutes=1))
        self.assertEqual((led.api_error_s, led.idle_s), (0, 120))

    def test_subagent_records_inside_the_main_file_are_ignored(self):
        t = (Transcript().prompt(0).tool_call(2, "m1", "Agent", "a1")
             .model(50, "s1", stop="end_turn", sidechain=True)
             .result(100, "a1"))
        led = ledger(t)
        self.assertEqual(led.subagent_s, 98)
        self.assertEqual(led.model_steps, 1)


class Headline(unittest.TestCase):
    def test_housekeeping_is_not_called_an_api_error(self):
        t = Transcript().prompt(0)
        t._add({"type": "system", "subtype": "compact_boundary", "timestamp": t._ts(50)})
        t.model(70, "m1", stop="end_turn")
        led = ledger(t)
        out = " ".join(render(led).split())
        self.assertNotIn("API error", out)
        self.assertIn("housekeeping such as compaction 71%", out)
        self.assertEqual(led.to_dict()["share_of_busy"]["api_errors"], 0)
        self.assertAlmostEqual(led.to_dict()["share_of_busy"]["other"], 0.7143)

    def test_api_errors_are_named_when_present(self):
        t = (Transcript().prompt(0).api_error(60).model(80, "m1", stop="end_turn"))
        out = " ".join(render(ledger(t)).split())
        self.assertIn("API errors and retries 75%", out)
        self.assertNotIn("housekeeping", out)


class SteppingIn(unittest.TestCase):
    def test_prompts_approvals_and_answers_are_counted(self):
        t = (Transcript().prompt(0)
             .tool_call(2, "m1", "Bash", "t1").result(9, "t1", approved_by="user_temporary")
             .tool_call(10, "m2", "Bash", "t2").result(11, "t2")
             .tool_call(12, "m3", "AskUserQuestion", "q1").result(40, "q1")
             .model(42, "m4", stop="end_turn")
             .prompt(60).prompt(61, "tick", meta=True))
        led = ledger(t)
        self.assertEqual((led.prompts, led.approvals, led.answers), (2, 1, 1))
        out = render(led)
        self.assertIn("Your interactions", out)
        self.assertIn("2 messages typed, 1 tool call approved, 1 question or plan answered", out)
        self.assertNotIn("rejected", out)
        self.assertEqual(led.to_dict()["interactions"],
                         {"prompts": 2, "approvals": 1, "rejections": 0, "answers": 1})

    def test_rejections_are_listed_when_there_are_any(self):
        t = (Transcript().prompt(0).tool_call(2, "m1", "Bash", "t1")
             .result(9, "t1", approved_by="user_reject", decision="reject"))
        self.assertIn("0 tool calls approved, 1 rejected,", render(ledger(t)))


class AutomaticMessages(unittest.TestCase):
    """Claude Code writes some user records itself. They are not messages you typed."""

    def notice(self, t, at):
        return t.prompt(at, "<task-notification>done</task-notification>",
                        origin="task-notification")

    def test_the_wait_for_a_background_task_is_not_waiting_on_you(self):
        t = self.notice(one_turn(), 617).model(620, "m3", stop="end_turn")
        led = ledger(t)
        self.assertEqual((led.between_turns_s, led.you_s), (600, 0))
        self.assertEqual(led.prompts, 1)
        self.assertEqual(led.model_s, 9)

    def test_a_notice_in_a_turn_that_never_closed_loses_no_time(self):
        t = Transcript().prompt(0).tool_call(2, "m1", "Bash", "t1").result(4, "t1")
        t = self.notice(t, 604)
        led = ledger(t)
        self.assertEqual(led.between_turns_s, 600)
        self.assertEqual(led.busy_s + led.you_s + led.between_turns_s + led.idle_s, 604)

    def test_the_model_answering_a_notice_is_model_time(self):
        t = self.notice(one_turn(), 617).model(625, "m3", stop="end_turn")
        self.assertEqual(ledger(t).model_s, 14)

    def test_a_message_marked_as_human_is_yours(self):
        led = ledger(one_turn().prompt(617, origin="human"))
        self.assertEqual((led.you_s, led.prompts), (600, 2))

    def test_a_compaction_summary_is_not_a_message_and_its_old_time_is_ignored(self):
        t = (Transcript().prompt(0).model(10, "m1", stop="end_turn")
             .prompt(1000).tool_call(1002, "m2", "Bash", "t1").result(1004, "t1")
             .system(1034, "compact_boundary").compact_summary(500)
             .model(1040, "m3", stop="end_turn"))
        led = ledger(t)
        self.assertEqual(led.prompts, 2)
        self.assertEqual(led.you_s, 990)
        self.assertEqual(led.other_s, 30)
        self.assertEqual(led.model_s, 18)

    def test_an_interrupt_marker_is_not_a_message_you_typed(self):
        t = (Transcript().prompt(0).model(5, "m1")
             .prompt(8, [{"type": "text", "text": "[Request interrupted by user]"}]))
        led = ledger(t)
        self.assertEqual(led.prompts, 1)
        self.assertEqual(led.you_s, 3)

    def test_a_slash_command_counts_once_not_again_for_its_output(self):
        t = (Transcript().prompt(0, "<command-name>/cost</command-name>")
             .prompt(1, "<local-command-stdout>done</local-command-stdout>"))
        self.assertEqual(ledger(t).prompts, 1)

    def test_a_message_that_only_mentions_those_markers_is_counted(self):
        led = ledger(Transcript().prompt(0, "why do I see [Request interrupted by user]?"))
        self.assertEqual(led.prompts, 1)


class SavedRules(unittest.TestCase):
    """Claude Code can label a call that matched a saved rule as the user's decision."""

    def run_bash(self, **kw):
        return ledger(Transcript().prompt(0).tool_call(2, "m1", "Bash", "t1")
                      .result(32, "t1", **kw))

    def test_a_saved_allow_rule_is_not_an_approval(self):
        led = self.run_bash(approved_by="user_permanent", reason_type="rule")
        self.assertEqual((led.approvals, led.you_s), (0, 0))
        self.assertEqual(led.tool_s, {"Bash": 30})

    def test_a_saved_deny_rule_is_not_your_rejection(self):
        led = self.run_bash(approved_by="user_reject", decision="reject", reason_type="rule")
        self.assertEqual((led.rejections, led.you_s), (0, 0))

    def test_saying_yes_and_do_not_ask_again_is_an_approval(self):
        led = self.run_bash(approved_by="user_permanent")
        self.assertEqual((led.approvals, led.approving_s), (1, 30))


class Steps(unittest.TestCase):
    def test_one_response_logged_per_block_counts_once(self):
        t = (Transcript().prompt(0)
             .model(1, "m1", blocks=("thinking",), stop="end_turn", tokens=40)
             .model(2, "m1", blocks=("text",), stop="end_turn", tokens=40))
        led = ledger(t)
        self.assertEqual(led.model_steps, 1)
        self.assertEqual(led.output_tokens, 40)

    def test_sessions_add_up(self):
        led = build([read_session(one_turn().write()), read_session(one_turn().write())])
        self.assertEqual(led.sessions, 2)
        self.assertEqual(led.model_s, 12)
        self.assertEqual(led.tool_calls, {"Bash": 2})


class Robustness(unittest.TestCase):
    def test_bad_lines_are_skipped_and_counted(self):
        t = one_turn().raw("{not json").raw("[1, 2]").raw("")
        led = ledger(t)
        self.assertEqual(led.skipped_lines, 2)
        self.assertEqual(led.model_s, 6)

    def test_records_without_a_timestamp_are_counted(self):
        t = (one_turn()
             .raw(json.dumps({"type": "assistant", "message": {"id": "x"}}))
             .raw(json.dumps({"type": "user", "timestamp": "yesterday"})))
        led = ledger(t)
        self.assertEqual(led.model_s, 6)
        self.assertEqual(led.undated_records, 2)
        self.assertIn("2 message or system record(s) without a readable time", render(led))

    def test_other_record_types_are_listed_in_json_only(self):
        t = (one_turn().raw(json.dumps({"type": "shiny-new-type"}))
             .raw(json.dumps({"type": "shiny-new-type"}))
             .raw(json.dumps({"no": "type"})))
        led = ledger(t)
        self.assertEqual(led.to_dict()["ignored_records"], {"shiny-new-type": 2, "unknown": 1})
        self.assertNotIn("shiny-new-type", render(led))

    def test_an_empty_file_gives_a_plain_message(self):
        led = ledger(Transcript())
        self.assertEqual(led.busy_s, 0)
        self.assertIn("No agent activity", render(led))

    def test_folders_skip_subagent_transcripts(self):
        root = Path(tempfile.mkdtemp())
        project = root / "-Users-me-code"
        (project / "abc" / "subagents").mkdir(parents=True)
        main_file = one_turn().write(project)
        one_turn().write(project / "abc" / "subagents")
        self.assertEqual(find_sessions([root]), [main_file])


SECRET = "sk-test-DO-NOT-PRINT-4242"


class Privacy(unittest.TestCase):
    """Reports carry numbers and tool names only."""

    def transcript(self):
        return (Transcript().prompt(0, f"my key is {SECRET}")
                .prompt(1, f"<local-command-stdout>{SECRET}</local-command-stdout>")
                .tool_call(2, "m1", "Bash", "t1", tool_input={"command": f"echo {SECRET}"})
                .result(5, "t1", output=SECRET)
                .model(6, "m2", stop="end_turn"))

    def test_text_report_never_contains_content(self):
        out = render(ledger(self.transcript()))
        self.assertNotIn(SECRET, out)
        self.assertNotIn("my key", out)

    def test_json_report_never_contains_content(self):
        out = json.dumps(ledger(self.transcript()).to_dict())
        self.assertNotIn(SECRET, out)
        self.assertNotIn("model words", out)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_text_report(self):
        code, out, _ = self.run_cli(str(one_turn().write()))
        self.assertEqual(code, 0)
        self.assertIn("Where this agent's time went", out)
        self.assertIn("the model took 35%", out)

    def test_json_report(self):
        code, out, _ = self.run_cli("--json", str(one_turn().write()))
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["seconds"]["model"], 6)
        self.assertEqual(data["steps"]["tool_calls"], {"Bash": 1})

    def test_no_transcripts_is_an_error(self):
        code, _, err = self.run_cli(tempfile.mkdtemp())
        self.assertEqual(code, 1)
        self.assertIn("no session transcripts", err)

    def test_idle_must_be_positive(self):
        with self.assertRaises(SystemExit):
            self.run_cli("--idle", "0", str(one_turn().write()))


if __name__ == "__main__":
    unittest.main()
