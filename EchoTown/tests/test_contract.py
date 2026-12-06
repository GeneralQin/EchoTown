"""Ten contract gates plus boundary regressions. All scenarios are fixtures."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import random
import tempfile
import unittest

from engine import Engine, EngineError, rule_decide
from engine.distortion import distort
from engine.fixtures import technical_fixture, start_branch
from engine.models import Claim, validate_scenario


def engine(mode="rules", scenario=None):
    return Engine(scenario or technical_fixture(), 7, mode, log_dir=None)


def proposal(context, *, kind=None, target=None, option=None):
    candidates = [a for a in context["allowed_actions"]
                  if (kind is None or a["type"] == kind) and (target is None or a["target"] == target)
                  and (option is None or a["option_id"] == option)]
    assert candidates, (kind, target, option, context["allowed_actions"])
    selected = candidates[0]
    return {"selected_option_id": selected["option_id"], "judgments": [],
            "basis": [selected["source_belief"]] if selected["source_belief"] else [],
            "trait_keys": list(context["character"]["traits"]), "explanation": "fixture fixed response"}


def choose(e, pid="p1", option="careful", request="r1", revision=None):
    current = e.current_choice(pid)
    return {"run_id": e.run_id, "request_id": request, "player_id": pid,
            "node_id": current["node_id"], "option_id": option,
            "expected_revision": e.revision if revision is None else revision}


def logical(value):
    if isinstance(value, dict):
        return {k: logical(v) for k, v in value.items() if k != "run_id"}
    if isinstance(value, list):
        return [logical(v) for v in value]
    return value


class ContractGates(unittest.TestCase):
    def test_01_ready_and_required_choices_gate(self):
        e = engine()
        e.join_player("p1", "c1")
        e.ready_player("p1", e.run_id)
        self.assertEqual(e.phase, "waiting")
        self.assertIsNone(e.prepare_step())
        e.join_player("p2", "c2")
        e.ready_player("p2", e.run_id)
        self.assertEqual(e.phase, "main")
        e.submit_choice(choose(e))
        self.assertEqual(e.phase, "main")
        self.assertEqual(e.snapshot()["pending_players"], ["p2"])
        self.assertIsNone(e.prepare_step(manual=True))
        self.assertEqual(e.current_choice("p2")["options"][0]["option_id"], "careful")

    def test_02_choices_ownership_idempotency_and_numbers(self):
        e = engine()
        e.join_player("p1", "c1"); e.join_player("p2", "c2")
        e.ready_player("p1", e.run_id); e.ready_player("p2", e.run_id)
        old_revision = e.revision
        request = choose(e)
        events = e.submit_choice(request)
        after = e.lens_character("c1")["char"]["traits"]
        self.assertEqual(after["fixture_care"], .8)
        self.assertEqual(e.lens_character("c1")["char"]["base_traits"]["fixture_care"], .4)
        self.assertEqual(e.lens_character("c2")["char"]["traits"]["fixture_care"], .4)
        revision = e.revision
        self.assertEqual(events, e.submit_choice(request))
        self.assertEqual(revision, e.revision)
        with self.assertRaises(EngineError):
            e.submit_choice({**request, "option_id": "quick"})
        with self.assertRaises(EngineError):
            e.submit_choice(choose(e, "p2", revision=old_revision))
        with self.assertRaises(EngineError):
            e.submit_choice({**choose(e, "p2"), "char_id": "c1"})
        with self.assertRaises(EngineError):
            e.submit_choice({**choose(e, "p2"), "expected_revision": True})
        e.submit_choice(choose(e, "p2", request="r2"))
        self.assertEqual(e.submit_choice(request), events)  # Retry after phase transition.

    def test_03_atomic_branch_handoff(self):
        e = start_branch(engine())
        self.assertEqual(e.phase, "branch")
        for cid in e.world.characters:
            char = e.lens_character(cid)["char"]
            self.assertEqual(char["controller"], "ai")
            self.assertEqual(char["traits"], char["branch_start_traits"])
        handoffs = [x for x in e.log() if x["type"] == "handoff"]
        self.assertEqual(len(handoffs), 2)
        self.assertEqual(len({x["revision"] for x in handoffs}), 1)
        with self.assertRaises(EngineError):
            e.submit_choice({"run_id": e.run_id, "request_id": "new", "player_id": "p1",
                             "node_id": "other", "option_id": "careful", "expected_revision": e.revision})

    def test_04_context_is_local_and_uses_updated_traits(self):
        s = technical_fixture()
        s["branch"]["facts"][0]["claim"]["intent"] = "HIDDEN_SECRET_NOT_FOR_MODEL"
        s["characters"][1]["persona_zh"] = "OTHER_PRIVATE_PERSONA"
        e = start_branch(engine(scenario=s))
        context = e.prepare_step()
        serialized = json.dumps(context)
        self.assertNotIn("HIDDEN_SECRET_NOT_FOR_MODEL", serialized)
        self.assertNotIn("OTHER_PRIVATE_PERSONA", serialized)
        self.assertNotIn("root_fact", serialized)
        self.assertNotIn("fact_id", serialized)
        self.assertEqual(context["character"]["traits"]["fixture_care"], .8)
        self.assertEqual(len(context["recent_experiences"]), 2)
        self.assertTrue(all(b["holder"] == "c1" for b in context["beliefs"]))
        context["character"]["traits"]["fixture_care"] = 0
        self.assertEqual(e.lens_character("c1")["char"]["traits"]["fixture_care"], .8)
        with self.assertRaises(EngineError):
            e.commit_decision(context, rule_decide(context), "rules")

    def test_05_reject_invalid_proposals_then_single_fallback(self):
        mutations = [
            lambda p: p.update(selected_option_id="fabricated"),
            lambda p: p.update(basis=["foreign_belief"]),
            lambda p: p.update(trait_keys=["unknown_trait"]),
            lambda p: p.update(judgments=[{"about": "c1", "stance": "suspect", "score": True, "basis": []}]),
            lambda p: p.update(judgments=[{"about": "c1", "stance": "suspect", "score": float("nan"), "basis": []}]),
            lambda p: p.update(judgments=[{"about": "invented_person", "stance": "suspect", "score": .5, "basis": []}]),
        ]
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                e = start_branch(engine("live"))
                context = e.prepare_step()
                p = proposal(context)
                mutate(p)
                events = e.commit_decision(context, p, "llm")
                self.assertEqual(e.mode, "rules")
                decisions = [x["payload"] for x in events if x["type"] == "decision"]
                self.assertEqual([x["attempt"] for x in decisions], [1, 2])
                self.assertEqual([x["validation_status"] for x in decisions], ["rejected", "accepted"])
                self.assertIsNone(decisions[0]["proposal"])
                self.assertIsNone(decisions[0]["executed_action_id"])
                self.assertEqual(sum(x["type"] == "action" for x in events), 1)
                self.assertEqual(e.tick, 3)
        e = start_branch(engine())
        ctx = e.prepare_step()
        invalid = proposal(ctx); invalid["basis"] = ["fabricated"]
        seq, tick = e.seq, e.tick
        with self.assertRaises(EngineError):
            e.commit_decision(ctx, invalid, "rules")
        self.assertEqual((e.seq, e.tick), (seq, tick))

    def test_06_two_hops_source_versions_and_initial_gaps(self):
        s = technical_fixture()
        s["distortion_params"]["ops"] = {"taint": {"base": 1}}
        e = start_branch(engine(scenario=s))
        ctx = e.prepare_step()
        e.commit_decision(ctx, proposal(ctx, kind="share", target="c2"), "rules")
        ctx = e.prepare_step()
        e.commit_decision(ctx, proposal(ctx, kind="share", target="c3"), "rules")
        chain = e.lens_chain("fixture_fact")
        first, second = chain["hops"]
        self.assertIsNone(first["parent_msg"])
        self.assertEqual(second["parent_msg"], first["msg_id"])
        self.assertEqual(first["claim"]["intent"], None)
        self.assertEqual(second["claim"]["intent"], None)
        self.assertEqual([x["slot"] for x in first["diff"]], ["tone"])
        self.assertEqual(second["diff"], [])  # Already negative, no invented second taint.
        self.assertTrue(any(x["slot"] == "intent" for x in chain["initial_observations"][0]["gaps"]))
        self.assertEqual(len(first["ops_applied"]), 5)
        self.assertEqual(second["source_belief"], first["listener_belief"])
        # Pure transform cannot access hidden truth.
        b = e.lens_character("c3")["beliefs"][0]
        cfg = {"ops": {"infer": {"base": 1}}, "infer_values": {"intent": ["fixture_suspected"]}}
        transformed, _, _ = distort(b, {}, cfg, random.Random(1))
        self.assertEqual(transformed["intent"], "fixture_suspected")

    def test_07_distortion_changes_action_and_scoped_correction(self):
        def run(taint):
            s = technical_fixture(); s["distortion_params"]["ops"] = {"taint": {"base": taint}}
            e = start_branch(engine(scenario=s))
            for target in ("c2", "c3"):
                ctx = e.prepare_step(); e.commit_decision(ctx, proposal(ctx, kind="share", target=target), "rules")
            ctx = e.prepare_step()
            ids = {a["option_id"] for a in ctx["allowed_actions"]}
            if "fixture_alert" in ids:
                e.commit_decision(ctx, proposal(ctx, option="fixture_alert"), "rules")
            else:
                e.commit_decision(ctx, proposal(ctx, kind="wait"), "rules")
            return e
        clean, e = run(0), run(1)
        self.assertEqual(clean.snapshot()["resources"]["fixture_alerts"], 0)
        self.assertEqual(e.snapshot()["resources"]["fixture_alerts"], 1)
        # c4/c5/c1 wait, then c2 can verify at tick 8.
        for _ in range(3):
            ctx = e.prepare_step(); e.commit_decision(ctx, proposal(ctx, kind="wait"), "rules")
        c3_before = e.lens_character("c3")["beliefs"]
        ctx = e.prepare_step()
        self.assertEqual(ctx["character"]["char_id"], "c2")
        e.commit_decision(ctx, proposal(ctx, kind="verify"), "rules")
        self.assertEqual(c3_before, e.lens_character("c3")["beliefs"])
        corrections = e.lens_chain("fixture_fact")["corrections"]
        self.assertTrue(corrections)
        self.assertTrue(all(c["holder"] == "c2" for c in corrections))
        self.assertEqual(corrections[-1]["after"]["claim"]["intent"], "fixture_authorized")
        # Cycle to c2, send newly obtained evidence version to c3; only then c3 updates.
        for _ in range(4):
            ctx = e.prepare_step(); e.commit_decision(ctx, proposal(ctx, kind="wait"), "rules")
        ctx = e.prepare_step(); e.commit_decision(ctx, proposal(ctx, kind="share", target="c3"), "rules")
        ctx = e.prepare_step()
        self.assertIn("fixture_resolve", {a["option_id"] for a in ctx["allowed_actions"]})
        e.commit_decision(ctx, proposal(ctx, option="fixture_resolve"), "rules")
        self.assertEqual(e.snapshot()["resources"]["fixture_resolved"], 1)

    def test_08_reproducible_log_and_twenty_resets(self):
        def run(e):
            start_branch(e)
            while e.phase == "branch":
                ctx = e.prepare_step(); e.commit_decision(ctx, rule_decide(ctx), "rules")
            return logical(e.log())
        first = run(engine())
        self.assertEqual(first, run(engine()))
        e = engine()
        runs = set()
        for _ in range(20):
            # reset keeps slots, clears readiness/traits/beliefs; helper joins idempotently.
            e.reset(seed=7)
            runs.add(e.run_id)
            self.assertEqual(e.phase, "waiting")
            self.assertFalse(any(p["ready"] for p in e.snapshot()["players"]))
            events = run(e)
            # Slot joins are preserved by reset, so subsequent runs have no join events.
            baseline = [x for x in first if not (x["type"] == "control" and x["payload"].get("operation") == "join")]
            current = [x for x in events if not (x["type"] == "control" and x["payload"].get("operation") == "join")]
            for record in baseline + current:
                record.pop("seq", None)
                record.pop("revision", None)
            # context_revision differs by two omitted joins; normalize separately.
            def omit_context_revision(value):
                if isinstance(value, dict):
                    return {k: omit_context_revision(v) for k, v in value.items() if k != "context_revision"}
                if isinstance(value, list):
                    return [omit_context_revision(v) for v in value]
                return value
            self.assertEqual(omit_context_revision(baseline), omit_context_revision(current))
            self.assertEqual(e.phase, "finished")
            self.assertEqual(len(e.lens_character("c1")["trait_changes"]), 1)
        self.assertEqual(len(runs), 20)

    def test_09_timeout_fallback_and_separate_text_source(self):
        e = start_branch(engine("live"))
        ctx = e.prepare_step()
        events = e.fail_decision(ctx, "timeout")
        self.assertTrue(any(x["type"] == "llm_fallback" for x in events))
        self.assertEqual(e.mode, "rules")
        self.assertFalse(e.llm_ok)
        e = start_branch(engine("live"))
        ctx = e.prepare_step()
        e.commit_decision(ctx, proposal(ctx, kind="share", target="c2"), "llm")
        decision = e.lens_character("c1")["latest_decision"]
        message = e.lens_chain("fixture_fact")["hops"][0]
        self.assertEqual(decision["decision_source"], "llm")
        self.assertEqual(message["text_source"], "template")
        self.assertEqual(e.mode, "live")
        self.assertTrue(e.llm_ok)

    def test_10_hanging_gateway_pause_reset_and_manual_once(self):
        async def check():
            e = start_branch(engine("live"))
            ctx = e.prepare_step()
            gate = asyncio.Event()
            async def gateway():
                await gate.wait()
                return proposal(ctx, kind="wait")
            task = asyncio.create_task(gateway())
            await asyncio.sleep(0)
            e.set_paused(True)
            self.assertIsNone(e.prepare_step())
            tick = e.tick
            gate.set()
            reply = await task
            with self.assertRaises(EngineError):
                e.commit_decision(ctx, reply, "llm")
            self.assertEqual(e.tick, tick)
            manual = e.prepare_step(manual=True)
            e.commit_decision(manual, proposal(manual, kind="wait"), "llm")
            self.assertEqual(e.tick, tick + 1)
            self.assertTrue(e.paused)
            with self.assertRaises(EngineError):
                e.commit_decision(manual, proposal(manual, kind="wait"), "llm")
            old = e.prepare_step(manual=True)
            e.reset()
            before = e.snapshot()
            with self.assertRaises(EngineError):
                e.fail_decision(old, "timeout")
            self.assertEqual(e.snapshot(), before)
            self.assertFalse(e.context_is_current(old))
        asyncio.run(check())


class BoundaryTests(unittest.TestCase):
    def test_multi_node_waits_only_for_required_player(self):
        s = technical_fixture()
        first = s["main"]["nodes"][0]
        second = deepcopy(first)
        first["required_players"] = ["c1"]
        first["options_by_player"].pop("c2")
        first["next_node_id"] = "node_2"
        second["node_id"] = "node_2"
        second["required_players"] = ["c2"]
        second["options_by_player"].pop("c1")
        s["main"]["nodes"].append(second)
        e = engine(scenario=s)
        e.join_player("p1", "c1"); e.join_player("p2", "c2")
        e.ready_player("p1", e.run_id); e.ready_player("p2", e.run_id)
        self.assertEqual(e.current_choice("p2")["options"], [])
        request = choose(e)
        e.submit_choice(request)
        self.assertEqual(e.snapshot()["pending_players"], ["p2"])
        e.submit_choice({**request, "request_id": "alias"})
        with self.assertRaises(EngineError):
            e.submit_choice({**request, "request_id": "alias", "option_id": "quick"})
        e.set_paused(True)
        with self.assertRaises(EngineError):
            e.submit_choice(choose(e, "p2"))
        e.set_paused(False)
        e.submit_choice(choose(e, "p2"))
        self.assertEqual(e.phase, "branch")

    def test_rule_decision_reacts_to_traits_and_beliefs(self):
        e = start_branch(engine())
        ctx = e.prepare_step()
        ctx["beliefs"][0]["confidence"] = 1.
        share = next(a for a in ctx["allowed_actions"] if a["type"] == "share")
        ctx["allowed_actions"] = [share, {"option_id": "verify:test", "type": "verify", "target": "test",
                                         "place": "lab", "source_belief": None, "description": "fixture"}]
        ctx["character"]["traits"] = {"fixture_care": 0.}
        self.assertEqual(rule_decide(ctx)["selected_option_id"], share["option_id"])
        ctx["character"]["traits"] = {"fixture_care": 1.}
        self.assertEqual(rule_decide(ctx)["selected_option_id"], "verify:test")

    def test_numeric_context_tampering_is_stale(self):
        e = start_branch(engine())
        ctx = e.prepare_step()
        ctx["manual"] = 0  # bool/int equality in Python must not bypass snapshot checks.
        with self.assertRaises(EngineError):
            e.commit_decision(ctx, proposal(ctx), "rules")

    def test_five_distortions_and_exact_transmission(self):
        b = {"claim": {"actor": "c1", "act": "test", "object": "x", "place": "lab", "time": 0,
                       "intent": "unknown", "certainty": "guess", "intensity": 0, "tone": "neutral"},
             "trust_in_source": .5, "depth": 2}
        for op in ("omit", "drop_hedge", "infer", "exaggerate", "taint"):
            cfg = {"ops": {op: {"base": 1}}, "infer_values": {"intent": ["test_guess"]}}
            _, ops, diff = distort(b, {}, cfg, random.Random(7))
            self.assertTrue(next(x for x in ops if x["op"] == op)["applied"])
            self.assertEqual(len(diff), 1)
        claim, ops, diff = distort(b, {}, {}, random.Random(7))
        self.assertEqual(claim, b["claim"])
        self.assertFalse(diff)
        self.assertFalse(any(x["applied"] for x in ops))

    def test_scenario_validation(self):
        mutations = [lambda s: s["characters"].pop(),
                     lambda s: s["characters"][0]["base_traits"].update(fixture_care=True),
                     lambda s: s["characters"][0]["base_traits"].update(fixture_care=float("inf")),
                     lambda s: s["main"]["nodes"][0].update(next_node_id="node_1"),
                     lambda s: s["branch"].update(end_condition={"type": "eval", "code": "bad"}),
                     lambda s: s["distortion_params"].update(ops={"taint": {"base": float("nan")}})]
        for mutate in mutations:
            s = technical_fixture(); mutate(s)
            with self.assertRaises(EngineError):
                validate_scenario(s)

    def test_logs_are_per_run_defensive_and_incremental(self):
        with tempfile.TemporaryDirectory() as folder:
            e = Engine(technical_fixture(), 7, "rules", log_dir=folder)
            start_branch(e)
            ctx = e.prepare_step(); e.commit_decision(ctx, proposal(ctx, kind="wait"), "rules")
            run_id = e.run_id
            disk = [json.loads(line) for line in (Path(folder) / f"{run_id}.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(disk, e.log())
            changed = e.log(); changed[0]["payload"]["seed"] = 999
            self.assertEqual(e.log()[0]["payload"]["seed"], 7)
            self.assertEqual([x["seq"] for x in e.log(5)], list(range(6, e.seq + 1)))
            e.reset()
            self.assertTrue((Path(folder) / f"{run_id}.jsonl").exists())
            self.assertTrue((Path(folder) / f"{e.run_id}.jsonl").exists())

    def test_dynamic_traits_and_clamping(self):
        s = technical_fixture()
        s["trait_schema"].append({"key": "new_dimension", "name": "测试维度", "description": "dynamic"})
        for c in s["characters"]:
            c["base_traits"]["new_dimension"] = .9
        for options in s["main"]["nodes"][0]["options_by_player"].values():
            options[0]["trait_delta"]["new_dimension"] = .5
        e = start_branch(engine(scenario=s))
        change = e.lens_character("c1")["trait_changes"][0]
        self.assertEqual(change["after"]["new_dimension"], 1)
        self.assertEqual(change["requested_delta"]["new_dimension"], .5)
        self.assertEqual(e.prepare_step()["character"]["traits"]["new_dimension"], 1)


if __name__ == "__main__":
    unittest.main()
