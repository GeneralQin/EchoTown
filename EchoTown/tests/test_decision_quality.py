"""Regression coverage for actor-local fallback and live candidate availability."""
import json
import unittest

from engine import Engine, rule_decide
from engine.fixtures import start_branch, technical_fixture
from tests.test_contract import proposal


def next_turn(engine) -> dict:
    """Wait through the other four characters' turns, then return the next context."""
    source = "llm" if engine.mode == "live" else "rules"
    for _ in range(4):
        context = engine.prepare_step()
        engine.commit_decision(context, proposal(context, kind="wait"), source)
    return engine.prepare_step()


class DecisionQualityTests(unittest.TestCase):
    def test_rules_wait_without_a_goal_and_live_can_move(self):
        scenario = technical_fixture()
        scenario["branch"]["allowed_action_types"] = ["wait", "move"]
        scenario["branch"]["actions"] = []
        engine = start_branch(Engine(scenario, 7, "live", log_dir=None))
        context = engine.prepare_step()
        self.assertEqual(rule_decide(context)["selected_option_id"], "wait")
        engine.commit_decision(context, proposal(context, option="move:annex"), "llm")
        context = next_turn(engine)
        self.assertEqual(context["character"]["location"], "annex")
        self.assertEqual(rule_decide(context)["selected_option_id"], "wait")
        self.assertIn("move:lab", {action["option_id"] for action in context["allowed_actions"]})

    def test_rules_follow_directed_route_to_own_known_evidence(self):
        scenario = technical_fixture()
        scenario["locations"] = [
            {"location_id": "lab", "neighbors": ["yard", "hall"]},
            {"location_id": "yard", "neighbors": ["lab"]},
            {"location_id": "hall", "neighbors": ["archive"]},
            {"location_id": "archive", "neighbors": ["hall"]},
            {"location_id": "isolated", "neighbors": ["lab"]},
        ]
        known = {**scenario["branch"]["evidence"][0], "holder": "c1", "place": "archive", "available_tick": 2}
        scenario["branch"]["evidence"] = [
            {**known, "evidence_id": "hidden_yard", "place": "yard", "known": False},
            {**known, "evidence_id": "other_yard", "place": "yard", "holder": "c2"},
            {**known, "evidence_id": "unreachable", "place": "isolated"},
            known,
        ]
        scenario["branch"]["allowed_action_types"] = ["wait", "verify", "move"]
        scenario["branch"]["actions"] = []
        engine = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        context = engine.prepare_step()
        choices = {action["option_id"]: action for action in context["allowed_actions"]}
        self.assertIsNone(choices["move:yard"]["target"])
        self.assertEqual(choices["move:hall"]["target"], known["evidence_id"])
        self.assertEqual(set(choices), {"wait", "move:yard", "move:hall"})
        serialized = json.dumps(context)
        for hidden in ("hidden_yard", "other_yard", "unreachable", "fixture_authorized"):
            self.assertNotIn(hidden, serialized)

        for expected in ("move:hall", "move:archive", f"verify:{known['evidence_id']}", "wait"):
            with self.subTest(expected=expected):
                decision = rule_decide(context)
                self.assertEqual(decision["selected_option_id"], expected)
                engine.commit_decision(context, decision, "rules")
                if expected != "wait":
                    context = next_turn(engine)

    def test_share_prefers_trusted_new_listener_and_keeps_live_reply(self):
        scenario = technical_fixture()
        scenario["distortion_params"] = {}
        scenario["known_relations"]["c2"] = {"c1": 1.0, "c3": 0.1, "c4": 0.9, "c5": 0.4}
        engine = start_branch(Engine(scenario, 7, "live", log_dir=None))
        context = engine.prepare_step()
        engine.commit_decision(context, proposal(context, kind="share", target="c2"), "llm")

        context = engine.prepare_step()
        allowed = {action["option_id"]: action for action in context["allowed_actions"]}
        reply = next(action for action in allowed.values() if action["type"] == "share" and action["target"] == "c1")
        reply_only = {**context, "allowed_actions": [allowed["wait"], reply]}
        self.assertEqual(rule_decide(reply_only)["selected_option_id"], "wait")
        selected = allowed[rule_decide(context)["selected_option_id"]]
        self.assertEqual((selected["type"], selected["target"]), ("share", "c4"))
        for _ in range(4):
            engine.commit_decision(context, proposal(context, kind="wait"), "llm")
            context = engine.prepare_step()
        self.assertFalse(any(action["type"] == "share" and action["target"] == "c2"
                             for action in context["allowed_actions"]))

    def test_rules_prefer_new_operation_and_live_can_repeat_prior_option(self):
        scenario = technical_fixture()
        scenario["branch"]["allowed_action_types"] = ["wait", "act"]
        scenario["branch"]["actions"] = [
            {"option_id": option_id, "type": "act", "actor": "c1", "description": option_id,
             "effect": {"resource": "operations", "delta": 1}}
            for option_id in ("first_operation", "second_operation")
        ]
        engine = start_branch(Engine(scenario, 7, "live", log_dir=None))
        context = engine.prepare_step()
        for expected in ("first_operation", "second_operation", "wait"):
            decision = rule_decide(context)
            self.assertEqual(decision["selected_option_id"], expected)
            if expected != "wait":
                engine.commit_decision(context, decision, "llm")
                context = next_turn(engine)

        engine.commit_decision(context, proposal(context, option="first_operation"), "llm")
        self.assertEqual(engine.snapshot()["resources"]["operations"], 3)

    def test_rules_can_send_fresh_evidence_to_the_original_speaker(self):
        scenario = technical_fixture()
        scenario["distortion_params"] = {}
        scenario["branch"]["evidence"][0]["available_tick"] = 0
        for character in scenario["characters"][2:]:
            character["location"] = "annex"
        engine = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        context = engine.prepare_step()
        engine.commit_decision(context, proposal(context, kind="share", target="c2"), "rules")
        context = engine.prepare_step()
        engine.commit_decision(context, proposal(context, kind="verify"), "rules")

        context = next_turn(engine)
        decision = rule_decide(context)
        selected = next(action for action in context["allowed_actions"]
                        if action["option_id"] == decision["selected_option_id"])
        self.assertEqual((selected["type"], selected["target"]), ("share", "c1"))
        belief = next(belief for belief in context["beliefs"] if belief["belief_id"] == selected["source_belief"])
        self.assertEqual(belief["claim"]["intent"], "fixture_authorized")

    def test_share_history_keeps_message_id_but_hides_listener_belief(self):
        engine = start_branch(Engine(technical_fixture(), 7, "live", log_dir=None))
        context = engine.prepare_step()
        decision = proposal(context, kind="share", target="c2")
        events = engine.commit_decision(context, decision, "llm")
        action = next(event["payload"] for event in events if event["type"] == "action")
        hop = engine.lens_chain("fixture_fact")["hops"][0]
        self.assertEqual(action["result"]["listener_belief"], hop["listener_belief"])

        context = next_turn(engine)
        self.assertNotIn(hop["listener_belief"], json.dumps(context))
        experience = next(entry for entry in context["recent_experiences"] if entry["kind"] == "action")
        self.assertEqual(experience["option_id"], decision["selected_option_id"])
        self.assertEqual(experience["target"], "c2")
        self.assertEqual(experience["result"], {"msg_id": hop["msg_id"]})

    def test_long_dynamic_option_ids_are_stable_distinct_and_selectable(self):
        scenario = technical_fixture()
        code = "地" * 160
        other_place = "地" * 159 + "点"
        scenario["locations"] += [code, other_place]
        scenario["characters"][1]["char_id"] = code
        scenario["player_character_ids"][1] = code
        node = scenario["main"]["nodes"][0]
        node["required_players"][1] = code
        node["options_by_player"][code] = node["options_by_player"].pop("c2")
        scenario["known_relations"] = {}
        scenario["branch"]["evidence"][0].update(holder="c1", evidence_id=code, available_tick=0)
        engine = start_branch(Engine(scenario, 7, "live", log_dir=None))
        context = engine.prepare_step()
        actions = context["allowed_actions"]
        self.assertEqual(len({action["option_id"] for action in actions}), len(actions))
        self.assertTrue(all(len(action["option_id"]) <= 160 for action in actions))
        self.assertIn("move:annex", {action["option_id"] for action in actions})
        another_run = start_branch(Engine(scenario, 7, "live", log_dir=None)).prepare_step()
        self.assertEqual(actions, another_run["allowed_actions"])

        for kind in ("share", "verify", "move"):
            decision = proposal(context, kind=kind, target=code) if kind != "move" else proposal(
                context, option=next(action["option_id"] for action in actions if action["place"] == code))
            events = engine.commit_decision(context, decision, "llm")
            self.assertTrue(any(event["type"] == "action" and event["payload"]["type"] == kind
                                for event in events))
            if kind != "move":
                context = next_turn(engine)
