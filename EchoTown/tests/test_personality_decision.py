"""Candidate-specific personality weights through handoff, fallback and live commits."""
from copy import deepcopy
import unittest

from engine import EngineError, rule_decide
from engine.decide import rule_scores
from engine.models import validate_scenario
from examples.personality_demo import RUMOR, prepare_teacher, scenario_fixture, fixed_proposal


VERIFY = "verify:resignation_register_copy"
NEUTRAL = dict.fromkeys("ARTDCE", 0.5)


def profile(d, r):
    return {**NEUTRAL, "D": d, "R": r}


def report(context):
    belief = next(b for b in context["beliefs"] if b["claim"]["object"] == RUMOR)
    return next(a for a in context["allowed_actions"]
                if a["target"] == "mayor" and a["source_belief"] == belief["belief_id"])


class PersonalityDecisionTests(unittest.TestCase):
    def test_equal_mean_swapped_dimensions_change_executed_action(self):
        contexts = []
        for d, r, verify_score, report_score, expected_type in (
            (.75, .45, 1.280, .675, "verify"),
            (.45, .75, .860, 1.065, "share"),
        ):
            engine, context = prepare_teacher(scenario_fixture(profile(d, r)))
            contexts.append(context)
            self.assertEqual(engine.lens_character("teacher")["char"]["controller"], "ai")
            for key, value in profile(d, r).items():
                self.assertAlmostEqual(context["character"]["traits"][key], value)
            rumor = next(b for b in context["beliefs"] if b["claim"]["object"] == RUMOR)
            self.assertEqual((rumor["kind"], rumor["source_char"]), ("heard", "resident"))
            self.assertAlmostEqual(rumor["confidence"], .6)
            self.assertAlmostEqual(rumor["trust_in_source"], .75)
            self.assertEqual(context["known_relations"]["mayor"], .8)
            scores = {s["option_id"]: s for s in rule_scores(context)}
            self.assertAlmostEqual(scores[VERIFY]["score"], verify_score)
            self.assertAlmostEqual(scores[report(context)["option_id"]]["score"], report_score)
            self.assertEqual(scores["wait"]["score"], .5)
            self.assertEqual(rule_scores(context), rule_scores(context))
            decision = rule_decide(context)
            self.assertEqual(decision["selected_option_id"],
                             VERIFY if expected_type == "verify" else report(context)["option_id"])
            self.assertEqual(set(decision["trait_keys"]), set(NEUTRAL))
            events = engine.commit_decision(context, decision, "rules")
            action = next(e["payload"] for e in events if e["type"] == "action")
            self.assertEqual(action["type"], expected_type)
            if expected_type == "share":
                message = next(e["payload"] for e in events if e["type"] == "message")
                self.assertEqual(message["to"], "mayor")
                self.assertEqual(message["claim"]["certainty"], "heard")
            else:
                self.assertEqual(action["result"]["evidence_id"], "resignation_register_copy")
            latest = engine.lens_character("teacher")["latest_decision"]
            self.assertEqual(latest["traits_used"], context["character"]["traits"])
            self.assertEqual(latest["rule_scores"], list(scores.values()))
            self.assertEqual(latest["candidate_trait_weights"][VERIFY]["D"], .8)
        first, second = contexts
        self.assertEqual(first["beliefs"], second["beliefs"])
        self.assertEqual(first["known_relations"], second["known_relations"])
        self.assertEqual(first["allowed_actions"], second["allowed_actions"])
        self.assertAlmostEqual(sum(first["character"]["traits"].values()),
                               sum(second["character"]["traits"].values()))

    def test_real_unmodified_mainline_paths(self):
        contexts = []
        for route, expected in (("DBADB", "verify"), ("BDDAC", "share")):
            engine, context = prepare_teacher(scenario_fixture(), route)
            contexts.append(context)
            decision = rule_decide(context)
            self.assertEqual(decision["selected_option_id"], VERIFY if expected == "verify" else report(context)["option_id"])
            events = engine.commit_decision(context, decision, "rules")
            self.assertEqual(next(e["payload"]["type"] for e in events if e["type"] == "action"), expected)
            self.assertEqual(len(engine.lens_character("teacher")["own_choices"]), 5)
        self.assertAlmostEqual(sum(contexts[0]["character"]["traits"].values()),
                               sum(contexts[1]["character"]["traits"].values()))

    def test_candidate_overrides_are_local_and_inherit_type_defaults(self):
        scenario = scenario_fixture(profile(.75, .45))
        branch = scenario["branch"]
        branch["decision_preferences"] = {"share": {"D": .1, "R": .2}}
        branch["candidate_preferences"].append({"type": "share", "target": "mayor", "weights": {"D": -.2}})
        _, context = prepare_teacher(scenario)
        self.assertEqual(report(context)["trait_weights"]["D"], -.5)
        self.assertNotIn("candidate_preferences", context)
        other = [a for a in context["allowed_actions"] if a["type"] == "share" and a != report(context)]
        self.assertTrue(other)
        for action in other:
            self.assertEqual(action["trait_weights"], {"D": -.2 if action["target"] == "mayor" else .1, "R": .2})
        scores = {a["option_id"]: a["factors"] for a in rule_scores(context)}
        self.assertAlmostEqual(scores[report(context)["option_id"]]["trait:D"], -.125)
        self.assertAlmostEqual(scores[other[0]["option_id"]]["trait:D"],
                               -.05 if other[0]["target"] == "mayor" else .025)
        # An explicit configured act has its own weight, unrelated to its siblings.
        branch["allowed_action_types"].append("act")
        branch["actions"] = [{"option_id": key, "type": "act", "description": key, "actor": "teacher"}
                             for key in ("inspect", "record")]
        branch["decision_preferences"]["act"] = {"R": .2}
        branch["candidate_preferences"].append({"type": "act", "option_id": "inspect", "weights": {"D": .9, "R": 0}})
        _, context = prepare_teacher(scenario)
        actions = {a["option_id"]: a for a in context["allowed_actions"]}
        self.assertEqual(actions["inspect"]["trait_weights"], {"R": 0, "D": .9})
        self.assertEqual(actions["record"]["trait_weights"], {"R": .2})

    def test_candidates_still_subject_to_availability(self):
        scenario = scenario_fixture()
        scenario["branch"]["evidence"][0]["known"] = False
        next(c for c in scenario["characters"] if c["char_id"] == "mayor")["location"] = "town_hall"
        _, context = prepare_teacher(scenario)
        self.assertFalse(any(a["type"] == "verify" or a["target"] == "mayor" for a in context["allowed_actions"]))

    def test_live_can_choose_alternate_and_timeout_uses_same_weights(self):
        scenario = scenario_fixture(profile(.75, .45))
        engine, context = prepare_teacher(scenario, mode="live")
        alternate = report(context)
        proposal = fixed_proposal(context, alternate)
        proposal.update(trait_keys=["D", "R"], explanation="先向镇长转告尚未核实的消息。")
        self.assertEqual(rule_decide(context)["selected_option_id"], VERIFY)
        engine.commit_decision(context, proposal, "llm")
        latest = engine.lens_character("teacher")["latest_decision"]
        self.assertEqual(latest["proposal"]["selected_option_id"], alternate["option_id"])
        self.assertEqual(latest["decision_source"], "llm")
        self.assertNotIn("rule_scores", latest)
        self.assertEqual(latest["candidate_trait_weights"][alternate["option_id"]], alternate["trait_weights"])
        for d, r in ((.75, .45), (.45, .75)):
            engine, context = prepare_teacher(scenario_fixture(profile(d, r)), mode="live")
            expected = rule_decide(context)
            events = engine.fail_decision(context, "timeout", elapsed_ms=500)
            self.assertEqual(sum(e["type"] == "action" for e in events), 1)
            latest = engine.lens_character("teacher")["latest_decision"]
            self.assertEqual(latest["decision_source"], "rules")
            self.assertEqual(latest["attempt"], 2)
            self.assertEqual(latest["proposal"], expected)
            self.assertEqual(latest["rule_scores"], rule_scores(context))

    def test_bad_candidate_preferences_are_rejected(self):
        for change in ({"weights": {"unknown": .5}}, {"weights": {"D": 1.1}}, {"weights": {"D": True}},
                       {"target": "unrecognized"}, {"type": "act"}, {"source_claim": {"unknown": "bad"}}):
            with self.subTest(change=change):
                scenario = scenario_fixture()
                scenario["branch"]["candidate_preferences"][0].update(change)
                with self.assertRaises(EngineError):
                    validate_scenario(scenario)
        scenario = scenario_fixture()
        scenario["branch"]["candidate_preferences"].append(deepcopy(scenario["branch"]["candidate_preferences"][0]))
        with self.assertRaises(EngineError):
            validate_scenario(scenario)
