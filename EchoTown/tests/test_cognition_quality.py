"""Regressions for observation origins, conflicting hearsay and local correction."""
from copy import deepcopy
from random import Random
import unittest

from engine import Engine
from engine.distortion import distort
from engine.fixtures import start_branch, technical_fixture
from tests.test_contract import proposal


FACT = "fixture_fact"
CORE = ["actor", "act", "object"]


def step(engine, actor, kind="wait", target=None):
    context = engine.prepare_step()
    assert context["character"]["char_id"] == actor
    return engine.commit_decision(context, proposal(context, kind=kind, target=target), "rules")


def active(engine, actor):
    return [belief for belief in engine.lens_character(actor)["beliefs"] if belief["status"] == "active"]


class CognitionQualityTests(unittest.TestCase):
    def test_echo_is_ignored_but_independent_witness_corroborates(self):
        scenario = technical_fixture()
        scenario["distortion_params"] = {}
        observation = scenario["branch"]["observations"][0]
        scenario["branch"]["observations"] += [deepcopy(observation),
                                               {**observation, "holder": "c3"}]
        engine = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        self.assertEqual(active(engine, "c1")[0]["confidence"], .6)
        step(engine, "c1", "share", "c2")
        step(engine, "c2", "share", "c4")
        step(engine, "c3", "share", "c2")
        before_echo, = active(engine, "c2")
        self.assertAlmostEqual(before_echo["confidence"], 1 - (1 - .6 * .8) ** 2)
        step(engine, "c4", "share", "c2")
        self.assertEqual(active(engine, "c2"), [before_echo])

        first, relay, independent, echo = engine.lens_chain(FACT)["hops"]
        self.assertEqual(relay["parent_msg"], first["msg_id"])
        self.assertEqual(echo["parent_msg"], relay["msg_id"])
        self.assertIsNone(independent["parent_msg"])
        self.assertEqual(echo["listener_belief"], before_echo["belief_id"])
        self.assertEqual(engine.lens_chain(FACT)["corrections"], [])
        gaps = {gap["slot"] for gap in engine.lens_chain(FACT)["initial_observations"][0]["gaps"]}
        self.assertTrue({"tone", "intensity", "intent"} <= gaps)

        # Send the identical wording again after receiving an independent source.
        step(engine, "c5")
        step(engine, "c1")
        step(engine, "c2", "share", "c4")
        second_relay = engine.lens_chain(FACT)["hops"][-1]
        self.assertEqual(relay["claim"], second_relay["claim"])
        self.assertEqual(second_relay["parent_msg"], first["msg_id"])
        self.assertEqual(second_relay["source_belief"], before_echo["belief_id"])
        self.assertAlmostEqual(active(engine, "c4")[0]["confidence"], 1 - (1 - .6 * .8 ** 2) ** 2)

        engine.reset()
        start_branch(engine)
        step(engine, "c1", "share", "c2")
        self.assertAlmostEqual(active(engine, "c2")[0]["confidence"], .6 * .8)

    def test_stronger_same_origin_conflict_cannot_replace_first_version(self):
        scenario = technical_fixture()
        scenario["known_relations"]["c3"].update(c1=.2, c2=1.)
        scenario["distortion_params"] = {"ops": {"taint": {"base": 0, "trait_weights": {"fixture_care": 1}}}}
        for options in scenario["main"]["nodes"][0]["options_by_player"].values():
            options[0]["trait_delta"]["fixture_care"] = 0
        scenario["main"]["nodes"][0]["options_by_player"]["c2"][0]["trait_delta"]["fixture_care"] = .6
        scenario["characters"][0]["base_traits"]["fixture_care"] = 0
        # Make the neutral tone explicit in the original testimony.
        scenario["branch"]["observations"][0]["slots"].append("tone")
        engine = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        step(engine, "c1", "share", "c3")
        before, = active(engine, "c3")
        for actor in ("c2", "c3", "c4", "c5"):
            step(engine, actor)
        step(engine, "c1", "share", "c2")
        step(engine, "c2", "share", "c3")
        self.assertEqual(engine.lens_chain(FACT)["hops"][-1]["claim"]["tone"], "negative")
        self.assertEqual(active(engine, "c3"), [before])
        self.assertEqual(engine.lens_chain(FACT)["corrections"], [])
        self.assertFalse(any(action["option_id"] == "fixture_alert"
                             for action in engine.prepare_step()["allowed_actions"]))

    def test_independent_conflicting_witnesses_can_collectively_correct(self):
        scenario = technical_fixture()
        scenario["distortion_params"] = {"ops": {"taint": {"trait_weights": {"fixture_care": 1}}}}
        observation = scenario["branch"]["observations"][0]
        observation["slots"].append("tone")
        scenario["branch"]["observations"] += [{**observation, "holder": cid, "confidence": .5}
                                               for cid in ("c2", "c3")]
        for character, care in zip(scenario["characters"], (0., 1., 1.)):
            character["base_traits"]["fixture_care"] = care
        for options in scenario["main"]["nodes"][0]["options_by_player"].values():
            options[0]["trait_delta"]["fixture_care"] = 0
        engine = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        step(engine, "c1", "share", "c4")
        step(engine, "c2", "share", "c4")
        disputed, = active(engine, "c4")
        self.assertEqual(disputed["claim"]["tone"], "neutral")
        self.assertEqual(engine.lens_chain(FACT)["corrections"], [])
        step(engine, "c3", "share", "c4")
        corrected, = active(engine, "c4")
        self.assertEqual(corrected["claim"]["tone"], "negative")
        self.assertAlmostEqual(corrected["confidence"], .64)
        correction, = engine.lens_chain(FACT)["corrections"]
        self.assertEqual(correction["belief_id"], disputed["belief_id"])
        self.assertEqual(correction["evidence"]["id"], corrected["source_msg"])

    def test_partial_verification_corrects_visible_slots_and_preserves_the_rest(self):
        scenario = technical_fixture()
        scenario["distortion_params"] = {"ops": {"taint": {"base": 1}, "infer": {"base": 1}},
                                         "infer_values": {"intent": ["fixture_suspected"]}}
        evidence = scenario["branch"]["evidence"][0]
        evidence.update(slots=CORE + ["tone"], available_tick=7, confidence=.2)
        engine = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        step(engine, "c1", "share", "c2")
        step(engine, "c2", "share", "c3")
        for actor in ("c3", "c4", "c5", "c1"):
            step(engine, actor)
        before, = active(engine, "c2")
        other_before, = active(engine, "c3")
        events = step(engine, "c2", "verify", evidence["evidence_id"])
        after, = active(engine, "c2")
        self.assertEqual(after["claim"]["intent"], "fixture_suspected")
        self.assertEqual(after["claim"], {**before["claim"], "tone": "neutral"})
        self.assertEqual(active(engine, "c1")[0]["claim"]["tone"], "neutral")
        self.assertEqual(active(engine, "c3"), [other_before])
        own_observation = next(event["payload"] for event in events if event["type"] == "observe")
        correction, = engine.lens_chain(FACT)["corrections"]
        self.assertEqual(correction["evidence"], {"kind": "observation", "id": own_observation["observation_id"]})
        self.assertEqual(correction["after"]["claim"], after["claim"])
        action = next(event["payload"] for event in events if event["type"] == "action")
        self.assertEqual(action["result"]["belief_id"], after["belief_id"])
        self.assertEqual(set(after), set(before))

    def test_hedge_loss_does_not_increase_confidence(self):
        scenario = technical_fixture()
        scenario["distortion_params"] = {"ops": {"drop_hedge": {"base": 1}}}
        engine = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        step(engine, "c1", "share", "c2")
        step(engine, "c2", "share", "c3")
        first, second = engine.lens_chain(FACT)["hops"]
        self.assertEqual([first["claim"]["certainty"], second["claim"]["certainty"]], ["heard", "seen"])
        self.assertEqual(second["parent_msg"], first["msg_id"])
        self.assertAlmostEqual(active(engine, "c3")[0]["confidence"], .6 * .8 ** 2)

    def test_distortion_ignores_an_unknown_intent_as_a_value(self):
        source = {"claim": {"intent": "unknown", "certainty": "guess", "intensity": 0, "tone": "neutral"},
                  "trust_in_source": 1., "depth": 0}
        params = {"ops": {"omit": {"base": 1}, "infer": {"base": 1}},
                  "infer_values": {"intent": ["unknown"]}}
        claim, ops, diff = distort(source, {}, params, Random(7))
        self.assertEqual(claim, source["claim"])
        self.assertEqual(diff, [])
        self.assertEqual(len(ops), 5)


if __name__ == "__main__":
    unittest.main()
