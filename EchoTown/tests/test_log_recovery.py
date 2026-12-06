import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from engine import Engine, EngineError, rule_decide
from engine.fixtures import start_branch, technical_fixture


class LogRecoveryTests(TestCase):
    def test_run_scoped_incremental_log_after_reset(self):
        engine = Engine(technical_fixture(), 7, "rules", log_dir=None)
        old_run = engine.run_id
        engine.reset()
        with self.assertRaises(EngineError) as error:
            engine.log(0, run_id=old_run)
        self.assertEqual(error.exception.code, "run_conflict")
        self.assertEqual(engine.log(0, run_id=engine.run_id), engine.log())

    def test_fallback_timing_and_executed_action_view(self):
        for invalid_proposal in (False, True):
            engine = start_branch(Engine(technical_fixture(), 7, "live", log_dir=None))
            ctx = engine.prepare_step()
            if invalid_proposal:
                events = engine.commit_decision(ctx, {}, "llm", elapsed_ms=42)
            else:
                events = engine.fail_decision(ctx, "timeout", elapsed_ms=42)
            fallback, = [e["payload"] for e in events if e["type"] == "llm_fallback"]
            self.assertEqual(fallback["elapsed_ms"], 42)
            lens = engine.lens_character(ctx["character"]["char_id"])
            self.assertIsNone(lens["next_action"])
            self.assertIsNotNone(lens["latest_decision"]["executed_action_id"])

    def test_retry_choice_after_partial_journal_write(self):
        with TemporaryDirectory() as directory:
            engine = Engine(technical_fixture(), 7, "rules", log_dir=directory)
            for pid, cid in (("p1", "c1"), ("p2", "c2")):
                engine.join_player(pid, cid)
                engine.ready_player(pid, engine.run_id)
            request = dict(run_id=engine.run_id, player_id="p1", request_id="r",
                           node_id="node_1", option_id="careful", expected_revision=engine.revision)
            path = Path(directory) / f"{engine.run_id}.jsonl"

            def partial_write():
                with path.open("ab") as stream:
                    stream.write(b'{"run_id":')
                raise OSError("interrupted write")

            with patch.object(engine, "_flush", side_effect=partial_write), self.assertRaises(OSError):
                engine.submit_choice(request)
            revision = engine.revision
            committed = engine.submit_choice(request)
            self.assertEqual(engine.revision, revision)
            self.assertEqual([e["type"] for e in committed], ["player_choice", "trait_change"])
            self.assertEqual(engine.submit_choice(request), committed)
            self.assertEqual([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()],
                             engine.log())

    def test_retry_prepare_returns_original_reservation_once(self):
        engine = start_branch(Engine(technical_fixture(), 7, "rules", log_dir=None))
        with patch.object(engine, "_flush", side_effect=OSError), self.assertRaises(OSError):
            engine.prepare_step()
        reserved = engine.snapshot()
        ctx = engine.prepare_step()
        self.assertEqual(ctx["decision_id"], reserved["decision_pending"]["decision_id"])
        self.assertEqual(engine.snapshot(), reserved)
        self.assertIsNone(engine.prepare_step())
        events = engine.commit_decision(ctx, rule_decide(ctx), "rules")
        self.assertEqual(sum(e["type"] == "action" for e in events), 1)
