"""Self-check for the usage-limit wait and nudge delivery of scripts/round_supervisor.py.

Ported from the Reconcile-loop template's tests/test_round_supervisor.py (the limit and nudge
tests only), run for both planner kinds. LLM-built, stdlib only; starts no agent and calls no Herdr.
Run: python3 -I scripts/test_round_supervisor.py
"""

import datetime
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "round_supervisor", ROOT / "scripts" / "round_supervisor.py"
)
rs = importlib.util.module_from_spec(_spec)
sys.modules["round_supervisor"] = rs  # dataclasses resolve annotations through sys.modules
_spec.loader.exec_module(rs)

CFG = rs.Config()
T0 = 1_000_000.0
# The agy quota screen of 2026-12-18 as Herdr showed it, less the account lines.
AGY_SCREEN = """\
⚠ You've reached your Google AI Ultra quota limit. Resets Dec 24 at 3:59 PM.
Add AI credits:

────────────────────────────────────────
>
────────────────────────────────────────
Antigravity CLI  quota limit reached
Quota limit reached  (Google AI Ultra)

> Add AI credits
  Purchase top-up credits in your browser
  Switch model
  Continue with another available model (/model)
  Not now
  Wait until quota resets Dec 24 at 3:59 PM

Keyboard: ↑/↓ Navigate  enter Select  esc Close

                                                  accept-edits · Claude Sonnet 5.5 · medium
"""
# agy 429 messages as its CLI log has them, with the wait each one names.
AGY_429 = {
    "Third-party quota reached. Please switch to Gemini models or upgrade your subscription to "
    "increase your limits. Resets in 162h32m13s": 162 * 3600 + 32 * 60 + 13,
    "5-hour third-party usage limit reached. Switch to Gemini models or wait for your limit to "
    "reset. Resets in 4h33m37s": 4 * 3600 + 33 * 60 + 37,
    "Individual quota reached. Please upgrade your subscription to increase your limits. "
    "Resets in 100h2m50s": 100 * 3600 + 2 * 60 + 50,
}


def utc(*parts):
    return datetime.datetime(*parts, tzinfo=datetime.UTC).timestamp()


def tracker(**kw):
    return rs.Tracker(**{"round": 4, "started": T0, "last_progress": T0, **kw})


def obs(after, **kw):
    base = {"now": T0 + after, "status": "idle", "sentinel": None, "activity": T0 + after}
    return rs.Observation(**{**base, **kw})


class FakeHerdr(rs.Herdr):
    """The agent list is scripted; every other Herdr command is a no-op."""

    def __init__(self, agents):
        super().__init__(lambda _cmd, _t: (0, "{}"))
        self.listed = agents

    def agents(self):
        return self.listed


def planner(kind):
    """The planner as Herdr lists it; an agy planner also reports its conversation."""
    agent = {"name": rs.AGENT, "agent": kind, "agent_status": "idle"}
    if kind == "agy":
        agent["agent_session"] = {"value": "conversation-1"}
    return agent


class PolicyTests(unittest.TestCase):
    def test_usage_limit_waits_without_nudging_but_only_for_a_bounded_time(self):
        t = tracker()
        limited = obs(CFG.silence_s, activity=T0, limited=True)
        self.assertEqual(rs.decide(CFG, t, limited).reason, "usage limit")
        self.assertEqual(t.nudges, 0)
        late = obs(CFG.silence_s + CFG.limit_max_s, activity=T0, limited=True)
        self.assertNotEqual(rs.decide(CFG, t, late).reason, "usage limit")

    def test_a_limit_notice_is_told_apart_from_talk_about_limits(self):
        agy_screen = (
            "⚠ You've reached your Google AI Ultra quota limit. Resets Dec 24 at 3:59 PM.\n"
            "Antigravity CLI  quota limit reached\n"
            "  Wait until quota resets Dec 24 at 3:59 PM\n"
        )
        for notice in (
            agy_screen,
            "Third-party quota reached. Please switch to Gemini models. Resets in 151h8m42s.",
            "5-hour third-party usage limit reached. Switch to Gemini models. Resets in 57m",
            "Individual quota reached. Please upgrade your subscription.",
            "You've hit your weekly limit · resets Dec 18, 2pm (UTC)",
            "5-hour limit reached ∙ resets 3pm",
            "You're out of extra usage",
        ):
            self.assertTrue(rs.limit_notice(notice, T0)[0], notice)
        rules = rs.harness_rules({"supervisor": {"lane_harnesses": ["claude", "codex"]}})
        self.assertIn("usage limit", rules)
        prompt = rs.ROUND_PROMPT + rs.DIAGNOSE_PROMPT + rules
        for talk in (prompt, "Approaching usage limit · resets at 3pm", "time limit reached"):
            self.assertFalse(rs.limit_notice(talk, T0)[0], talk[:60])

    def test_the_notices_that_stopped_the_loops_read_as_limits_with_their_reset(self):
        now = utc(2026, 12, 18, 9, 0)
        reset = datetime.datetime(2026, 12, 24, 15, 59).astimezone().timestamp()
        self.assertEqual(rs.limit_notice(AGY_SCREEN, now), (True, reset))
        for text, wait in AGY_429.items():
            self.assertEqual(rs.limit_notice(text, now), (True, now + wait), text)
            self.assertLess(wait, CFG.limit_reset_max_s)  # a weekly quota is believed
        weekly = "You've hit your weekly limit · resets Dec 18, 2pm (UTC)"
        self.assertEqual(rs.limit_notice(weekly, now), (True, utc(2026, 12, 18, 14, 0)))
        five_hour = "You've hit your 5-hour limit · resets 3pm (UTC)"
        self.assertEqual(rs.limit_notice(five_hour, now), (True, utc(2026, 12, 18, 15, 0)))
        limited, until = rs.limit_notice(
            "Usage limit reached · set to continue automatically at 2pm", now
        )
        self.assertTrue(limited)
        local = rs.time.localtime(until)  # no zone on the notice: local time
        self.assertEqual((local.tm_hour, local.tm_min), (14, 0))
        self.assertLess(abs(until - now), 86400)

    def test_the_reset_time_is_read_from_the_notice(self):
        now = utc(2026, 12, 18, 9, 0)
        self.assertEqual(rs.parse_reset("Resets in 151h8m42s.", now), now + 151 * 3600 + 522)
        self.assertEqual(rs.parse_reset("resets in 57m", now), now + 57 * 60)
        claude = "You've hit your weekly limit · resets Dec 18, 2pm (UTC)"
        self.assertEqual(rs.parse_reset(claude, now), utc(2026, 12, 18, 14, 0))
        late = utc(2026, 12, 18, 22, 0)
        self.assertEqual(rs.parse_reset("resets 3am (UTC)", late), utc(2026, 12, 19, 3, 0))
        # a time that has just passed is today's, not tomorrow's
        passed = utc(2026, 12, 18, 15, 4)
        self.assertEqual(rs.parse_reset("resets 3pm (UTC)", passed), utc(2026, 12, 18, 15, 0))
        new_year = utc(2026, 12, 30, 9, 0)
        self.assertEqual(rs.parse_reset("resets Jan 2, 9am (UTC)", new_year), utc(2027, 1, 2, 9, 0))
        local = datetime.datetime(2026, 12, 24, 15, 59).astimezone().timestamp()
        self.assertEqual(rs.parse_reset("quota limit. Resets Dec 24 at 3:59 PM.", now), local)
        self.assertEqual(rs.parse_reset("resets 1pm (UTC)\nResets in 2h", now), now + 7200)
        auto = "Usage limit reached · set to continue automatically at 2pm (UTC)"
        self.assertEqual(rs.parse_reset(auto, now), utc(2026, 12, 18, 14, 0))
        self.assertIsNone(rs.parse_reset("Individual quota reached.", now))
        self.assertIsNone(rs.parse_reset("resets Foo 31, 2pm", now))

    def test_a_named_reset_is_waited_out_then_the_planner_is_asked_to_continue(self):
        t = tracker()
        until = T0 + 30 * 3600  # far beyond limit_max_s and the round cap
        seen = obs(600, activity=T0, limited=True, limit_until=until)
        self.assertEqual(rs.decide(CFG, t, seen).kind, "wait")
        self.assertTrue(t.had_limit)
        # "resets in 30h" ages on screen: reading it again later must not move the reset
        aged = obs(29 * 3600, activity=T0, limited=True, limit_until=until + 29 * 3600)
        action = rs.decide(CFG, t, aged)
        self.assertEqual(action.kind, "wait")
        self.assertTrue(action.reason.startswith("usage limit until "))
        due = obs(30 * 3600 + CFG.limit_margin_s, activity=T0, limited=True, limit_until=until)
        self.assertEqual(rs.decide(CFG, t, due).kind, "resume")
        self.assertEqual((t.nudges, t.limit_probes, t.limited_since), (0, 1, None))
        # the wait counts neither towards the round cap nor as time without progress
        self.assertEqual(rs.decide(CFG, t, obs(30 * 3600 + CFG.limit_margin_s + 60)).kind, "wait")

    def test_a_reset_that_passed_or_is_not_believable(self):
        stale = obs(600, activity=T0, limited=True, limit_until=T0 - 3600)
        self.assertEqual(rs.decide(CFG, tracker(), stale).kind, "resume")
        far = T0 + 600 + CFG.limit_reset_max_s + 1
        absurd = obs(600, activity=T0, limited=True, limit_until=far)
        self.assertEqual(rs.decide(CFG, tracker(), absurd).reason, "usage limit")

    def test_a_stale_notice_on_a_silent_planner_is_probed_with_spacing(self):
        t = tracker()
        stale = {"activity": T0, "limited": True, "limit_until": T0 - 3600}
        self.assertEqual(rs.decide(CFG, t, obs(600, **stale)).kind, "resume")
        t.last_nudge = T0 + 600  # as step() does
        self.assertEqual(rs.decide(CFG, t, obs(600 + CFG.poll_s, **stale)).kind, "wait")
        self.assertEqual(t.limit_probes, 1)
        again = obs(600 + CFG.limit_margin_s, **stale)
        self.assertEqual(rs.decide(CFG, t, again).kind, "resume")

    def test_a_limit_without_a_reset_time_is_probed_a_bounded_number_of_times(self):
        t, at = tracker(), 600
        for _ in range(CFG.max_nudges):
            waiting = rs.decide(CFG, t, obs(at, activity=T0, limited=True))
            self.assertEqual((waiting.kind, waiting.reason), ("wait", "usage limit"))
            at += CFG.limit_max_s
            self.assertEqual(rs.decide(CFG, t, obs(at, activity=T0, limited=True)).kind, "resume")
            t.last_nudge = T0 + at  # as step() does
            at += 600
        # the probes are spent: a stale notice no longer shields a silent session
        spent = obs(at + CFG.silence_s, activity=T0, limited=True)
        self.assertEqual(rs.decide(CFG, t, spent).kind, "nudge_silent")

    def test_a_limit_that_clears_by_itself_is_not_counted_as_round_time(self):
        t = tracker()
        rs.decide(CFG, t, obs(600, activity=T0, limited=True))
        self.assertEqual(rs.decide(CFG, t, obs(4200)).kind, "wait")
        self.assertEqual((t.limited_total, t.limited_since), (3600, None))

    def test_undelivered_nudges_recycle_for_their_own_reason(self):
        t = tracker(undelivered=CFG.max_nudges)
        action = rs.decide(CFG, t, obs(CFG.silence_s, activity=T0))
        self.assertEqual(action.kind, "recycle")
        self.assertIn("could not be delivered", action.reason)

    def test_a_round_lost_to_a_usage_limit_does_not_trip_the_breaker(self):
        t = tracker(main_at_start="a", recycles=1, no_advance=2)
        self.assertIsNone(rs.after_round(CFG, t, recycled=True, main_sha="a", limited=True))
        self.assertEqual((t.recycles, t.no_advance), (1, 2))
        self.assertEqual(rs.after_round(CFG, t, recycled=True, main_sha="a").kind, "diagnose")
        t = tracker(main_at_start="a", recycles=1, no_advance=2)
        self.assertIsNone(rs.after_round(CFG, t, recycled=False, main_sha="b", limited=True))
        self.assertEqual((t.recycles, t.no_advance), (0, 0))


class StateTests(unittest.TestCase):
    """Tests that touch the supervisor's state directory, redirected to a temp dir."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for name in ("STATE", "ROOT"):
            patcher = mock.patch.object(rs, name, self.tmp)
            patcher.start()
            self.addCleanup(patcher.stop)

    def quiet_supervisor(self, herdr, kind):
        """A supervisor in round 3 whose planner has written nothing since the round began."""
        sup = rs.Supervisor(CFG, (), herdr, kind=kind)
        sup.session = "s"
        sup.refresh_progress = sup.check_dead_lanes = lambda _now: None
        patcher = mock.patch.object(rs, "newest_activity", lambda _session, floor, _kind: floor)
        patcher.start()
        self.addCleanup(patcher.stop)
        return sup

    def test_a_nudge_that_is_not_delivered_does_not_spend_a_nudge(self):
        class Deaf(FakeHerdr):
            rc = 1

            def prompt(self, text):
                return self.rc, "a choice is open on the planner's screen"

        for kind in rs.AGENT_KINDS:
            with self.subTest(kind=kind):
                herdr = Deaf([planner(kind)])
                sup = self.quiet_supervisor(herdr, kind)
                now = rs.time.time()
                sup.t = rs.Tracker(round=3, started=now - CFG.silence_s - 60, last_progress=now)
                self.assertTrue(sup.step())
                self.assertEqual((sup.t.nudges, sup.t.undelivered), (0, 1))
                self.assertIn("did not reach", rs.read_news()[-1]["text"])
                herdr.rc, sup.t.last_nudge = 0, 0.0
                self.assertTrue(sup.step())
                self.assertEqual((sup.t.nudges, sup.t.undelivered), (1, 0))

    def test_a_limit_is_waited_out_then_its_chooser_closed_and_the_planner_asked_on(self):
        class Limited(FakeHerdr):
            def __init__(self, agents):
                super().__init__(agents)
                self.sent, self.pressed = [], []

            def screen(self):
                return "Antigravity CLI  quota limit reached\nThird-party quota. Resets in 2h0m0s."

            def prompt(self, text):
                self.sent.append(text)
                return 0, ""

            def keys(self, *keys):
                self.pressed.append(keys)

        for kind in rs.AGENT_KINDS:
            with self.subTest(kind=kind):
                herdr = Limited([planner(kind)])
                sup = self.quiet_supervisor(herdr, kind)
                now = rs.time.time()
                sup.t = rs.Tracker(round=3, started=now - 600, last_progress=now)
                self.assertTrue(sup.step())
                self.assertAlmostEqual(sup.t.limit_until, now + 7200, delta=5)
                self.assertEqual((herdr.sent, sup.t.nudges), ([], 0))
                news = rs.read_news()[-1]["text"]
                self.assertTrue(news.startswith("Waiting on a usage limit until "), news)
                sup.t.limit_until = now - CFG.limit_margin_s  # the reset time has come
                with mock.patch.object(rs.time, "sleep"):
                    self.assertTrue(sup.step())
                self.assertEqual(herdr.pressed, [("esc",)])
                self.assertIn("Continue round 3", herdr.sent[0])
                self.assertEqual((sup.t.nudges, sup.t.limit_probes), (0, 1))
                self.assertGreaterEqual(sup.t.last_nudge, now)

    def test_a_working_planner_is_asked_to_continue_without_esc(self):
        pressed = []

        class Working(FakeHerdr):
            def screen(self):
                return AGY_SCREEN

            def keys(self, *keys):
                pressed.append(keys)

        sup = self.quiet_supervisor(Working([{**planner("agy"), "agent_status": "working"}]), "agy")
        now = rs.time.time()
        sup.t = rs.Tracker(round=3, started=now - 600, last_progress=now)
        sup.t.limited_since, sup.t.limit_until = now - 300, now - CFG.limit_margin_s
        with mock.patch.object(rs.time, "sleep"):
            self.assertTrue(sup.step())
        self.assertEqual((pressed, sup.t.limit_probes), ([], 1))


class RoleModelTests(unittest.TestCase):
    MODELS = {
        "supervisor": {
            "models": {
                "claude": {
                    "planner": "claude-opus-5-5",
                    "increment": ["claude-opus-5-5", "claude-sonnet-5-5"],
                    "consult": "claude-fable-5-2",
                },
                "agy": {"planner": "claude-opus-5-5-high"},
            }
        }
    }

    def pinned(self, config, extra=(), **kw):
        with mock.patch.object(rs, "CONFIG", config):
            sup = rs.Supervisor(CFG, extra, rs.Herdr(lambda _c, _t: (0, "{}")), **kw)
            sup.pin_model()
        return sup

    def test_the_planner_is_pinned_to_the_tables_model(self):
        for extra in ((), ("--model=opus",), ("--model", "opus")):
            with self.subTest(extra=extra):
                sup = self.pinned(self.MODELS, extra, kind="claude")
                self.assertEqual(sup.model, "claude-opus-5-5")
                self.assertEqual(sup.extra.count("--model"), 1)
                self.assertIn("Agent(model:fable)", sup.extra[sup.extra.index("--settings") + 1])
        agy = self.pinned(self.MODELS, kind="agy")
        self.assertEqual(agy.extra[-2:], ("--model", "claude-opus-5-5-high"))

    def test_an_unnamed_or_unlisted_planner_model_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "name the model"):
            self.pinned({}, kind="claude")
        for extra in (("--model", "fable"), ("--model=sonnet",)):
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                self.pinned(self.MODELS, extra, kind="claude")

    def test_the_round_audit_posts_one_issue_and_covers_the_time_between_rounds(self):
        sup = self.pinned(self.MODELS, kind="claude")
        since, posted = [], []

        def fake(_table, start, **_kw):
            since.append(start)
            return [("claude-fable-5-2", "planner", 7)] if len(since) == 1 else []

        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(rs, "STATE", Path(tmp)),
            mock.patch.object(rs, "CONFIG", self.MODELS),
            mock.patch.object(rs, "news", lambda *a, **_k: posted.append(a)),
            mock.patch.object(rs.loop_models, "audit", fake),
            mock.patch.object(rs.loop_models, "lane_paths", lambda _r: []),
        ):
            sup.t.started = 5.0
            sup.audit_models(100.0)
            sup.audit_models(200.0)
        self.assertEqual(since, [5.0, 100.0])
        self.assertEqual([p[0] for p in posted], ["issue"])
        self.assertIn("claude-fable-5-2", posted[0][1])


class AdoptOtherCliTests(unittest.TestCase):
    def test_a_model_given_for_one_cli_does_not_block_adopting_a_round_of_another(self):
        table = {"claude": {"planner": "claude-opus-5-5"}, "agy": {"planner": "agy-high"}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rs, "STATE", Path(tmp)):
            current = {"round": 3, "session": "s", "tab": "t", "started": 1.0, "agent_kind": "agy"}
            (Path(tmp) / "current.json").write_text(json.dumps(current))
            herdr = mock.Mock()
            herdr.agent.return_value = {"cwd": str(rs.ROOT), "agent": "agy"}
            with mock.patch.object(rs, "CONFIG", {"supervisor": {"models": table}}):
                extra = ("--model", "opus", "--verbose")
                sup = rs.Supervisor(rs.Config(), extra, herdr, kind="claude")
                sup.pin_model()
                self.assertTrue(sup.adopt())
        self.assertEqual(sup.model, "agy-high")
        self.assertIn("--verbose", sup.extra)


if __name__ == "__main__":
    unittest.main()
