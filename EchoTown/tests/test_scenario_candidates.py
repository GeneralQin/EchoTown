"""End-to-end coverage for scenario-defined action availability."""
from copy import deepcopy
import unittest

from engine import Engine, EngineError, rule_decide
from engine.decide import rule_scores, validate_proposal
from engine.fixtures import start_branch, technical_fixture
from engine.models import validate_scenario
from tests.test_contract import proposal
from tests.test_mainline import load


COMPARE = "compare_resignation_dates"
DATES = ("archive_resignation_filed_date", "archive_resignation_signature_date")


def turn_for(engine, actor):
    for _ in range(5):
        ctx = engine.prepare_step()
        if ctx["character"]["char_id"] == actor:
            return ctx
        engine.commit_decision(ctx, proposal(ctx, kind="wait"), "llm")
    raise AssertionError(f"Missing turn for {actor}")


def choice_by_id(ctx, option_id):
    return next((item for item in ctx["allowed_actions"] if item["option_id"] == option_id), None)


def rumor_scenario():
    scenario = technical_fixture()
    scenario["known_relations"] = {}
    scenario["characters"][0]["tags"] = ["recorder"]
    scenario["branch"] = {
        "facts": [{"fact_id": "square_rumor", "tick": 0,
                   "claim": {"actor": "c4", "act": "声称", "object": "广场公告有误"}},
                  {"fact_id": "town_notice", "tick": 0,
                   "claim": {"actor": "c4", "act": "发布", "object": "广场公告"}}],
        "observations": [{"holder": "c2", "fact_id": "square_rumor",
                          "slots": ["actor", "act", "object"], "certainty": "heard"}],
        "evidence": [{"evidence_id": "posted_notice", "holder": "c1", "fact_id": "town_notice",
                      "place": "annex", "available_tick": 4, "known": True, "description": "查阅公告原件",
                      "slots": ["actor", "act", "object"]}],
        "allowed_action_types": ["wait", "share", "move", "verify", "act"],
        "actions": [{"option_id": "ask_source", "type": "act", "target": "c4", "place": "lab",
                     "description": "询问已知的消息来源", "conditions": {
                         "beliefs": [{"claim": {"actor": "c4", "object": "广场公告有误"},
                                      "kind": "heard", "min_confidence": .5}],
                         "target_known": True, "target_present": True, "once": True,
                         "required_tags": ["recorder"], "known_evidence": ["posted_notice"],
                         "from_turn": 6, "through_turn": 12}},
                    {"option_id": "closing_marker", "type": "act", "actor": "c1", "description": "整理记录",
                     "conditions": {"from_turn": 6, "through_turn": 6}}],
        "end_condition": None, "max_decisions": 20,
    }
    scenario["distortion_params"] = {}
    return scenario


class ScenarioCandidatesTests(unittest.TestCase):
    def test_archive_share_two_claims_then_compare(self):
        scenario = load()
        scenario["distortion_params"] = {"ops": {"infer": {"base": 1}},
                                         "infer_values": {"intent": ["unsupported_motive"]}}
        engine = start_branch(Engine(scenario, 7, "live", log_dir=None))
        for root in DATES:
            chain = engine.lens_chain(root)
            self.assertIsNone(chain["fact"])
            self.assertEqual({record["holder"] for record in chain["main_observations"]}, {"resident", "teacher"})
            self.assertTrue(all(record["tick"] == 4 for record in chain["main_observations"]))

        guard = turn_for(engine, "guard")
        self.assertEqual(guard["beliefs"], [])
        self.assertIsNone(choice_by_id(guard, COMPARE))
        engine.commit_decision(guard, proposal(guard, kind="wait"), "llm")

        residents = []
        for index in range(2):
            resident = turn_for(engine, "resident")
            if not residents:
                residents = resident["beliefs"]
            self.assertEqual({b["kind"] for b in resident["beliefs"]}, {"observed"})
            bid = residents[index]["belief_id"]
            engine.commit_decision(resident, proposal(resident, option=f"share:{bid}:guard"), "llm")
            if index == 0:
                teacher = turn_for(engine, "teacher")
                same_claim = next(b for b in teacher["beliefs"] if b["claim"] == residents[0]["claim"])
                echo = proposal(teacher, option=f"share:{same_claim['belief_id']}:guard")
                engine.commit_decision(teacher, echo, "llm")
            guard = turn_for(engine, "guard")
            self.assertEqual(len(guard["beliefs"]), index + 1)
            self.assertEqual({(b["kind"], b["source_char"], b["depth"]) for b in guard["beliefs"]},
                             {("heard", "resident", 1)})
            self.assertFalse(any(x["kind"] == "main_observation" for x in guard["recent_experiences"]))
            self.assertTrue(all(b["claim"]["intent"] is None and b["claim"]["time"] is None
                                for b in guard["beliefs"]))
            if index == 0:
                self.assertAlmostEqual(guard["beliefs"][0]["confidence"], .8 * .7)
                self.assertIsNone(choice_by_id(guard, COMPARE))
                engine.commit_decision(guard, proposal(guard, kind="wait"), "llm")

        compare = choice_by_id(guard, COMPARE)
        required = [b["belief_id"] for b in guard["beliefs"]]
        self.assertEqual(compare["required_belief_ids"], required)
        fixed_model = proposal(guard, option=COMPARE)
        with self.assertRaises(EngineError):
            validate_proposal(guard, fixed_model)
        fixed_model["basis"] = required
        fixed_model["judgments"] = [{"about": "档案馆辞职申请", "stance": "suspect", "score": .4, "basis": required}]
        fixed_model["explanation"] = "两条日期有出入，可能有人改过。"
        engine.commit_decision(guard, fixed_model, "llm")
        lens = engine.lens_character("guard")
        self.assertEqual(lens["latest_decision"]["candidate_requirements"][COMPARE], required)
        self.assertEqual(lens["judgments"][-1]["basis"], required)
        for root, origin, heard in zip(DATES, residents, guard["beliefs"]):
            chain = engine.lens_chain(root)
            self.assertEqual(chain["hops"][0]["source_belief"], origin["belief_id"])
            self.assertEqual(chain["hops"][0]["msg_id"], heard["source_msg"])
            creation = next(e for e in engine.log() if e["type"] == "belief_change"
                            and e["payload"]["belief_id"] == origin["belief_id"])
            memory = next(record for record in chain["main_observations"] if record["holder"] == "resident")
            self.assertEqual(creation["payload"]["trigger"], {"kind": "observation", "id": memory["observation_id"]})

    def test_archive_retry_reset_and_transfer(self):
        engine = Engine(load(), 7, "rules", log_dir=None)
        old_run = engine.run_id
        start_branch(engine)
        def archive_creations():
            return [event for event in engine.log() if event["type"] == "belief_change"
                    and event["payload"]["trigger"]["id"].startswith("main_obs_")]
        original = archive_creations()
        self.assertEqual(len(original), 4)
        stored = next(e["payload"] for e in reversed(engine.log()) if e["type"] == "player_choice")
        retry = {k: stored[k] for k in ("run_id", "request_id", "player_id", "node_id", "option_id")}
        retry["expected_revision"] = engine.revision
        event_count = len(engine.log())
        engine.submit_choice(retry)
        self.assertEqual(len(engine.log()), event_count)
        ctx = engine.prepare_step()
        engine.commit_decision(ctx, rule_decide(ctx), "rules")
        self.assertEqual(archive_creations(), original)
        engine.reset()
        self.assertNotEqual(engine.run_id, old_run)
        self.assertEqual(engine.lens_character("resident")["beliefs"], [])
        with self.assertRaises(EngineError):
            engine.lens_chain(DATES[0])
        with self.assertRaises(EngineError):
            engine.submit_choice(retry)
        start_branch(engine)
        self.assertEqual({event["run_id"] for event in archive_creations()}, {engine.run_id})
        self.assertEqual(len(archive_creations()), 4)

        scenario = load()
        scenario["memory_transfer"]["own_observations"] = False
        private = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        lens = private.lens_character("resident")
        self.assertEqual(lens["beliefs"], [])
        self.assertFalse(any(x["kind"] == "main_observation" for x in lens["experiences"]))
        self.assertTrue(any(e["type"] == "observe" and e["payload"].get("node_id") == "part_3"
                            for e in private.log()))

    def test_square_candidate_checks_actor_knowledge_place_permission_time_and_completion(self):
        engine = start_branch(Engine(rumor_scenario(), 7, "live", log_dir=None))
        first = engine.prepare_step()
        self.assertIsNone(choice_by_id(first, "ask_source"))
        self.assertIsNone(choice_by_id(first, "closing_marker"))
        engine.commit_decision(first, proposal(first, kind="wait"), "llm")
        speaker = engine.prepare_step()
        self.assertIsNone(choice_by_id(speaker, "ask_source"))
        engine.commit_decision(speaker, proposal(speaker, kind="share", target="c1"), "llm")

        target = turn_for(engine, "c4")
        self.assertEqual(target["beliefs"], [])
        engine.commit_decision(target, proposal(target, kind="move", target=None, option="move:annex"), "llm")
        recorder = turn_for(engine, "c1")
        self.assertIsNone(choice_by_id(recorder, "ask_source"))
        self.assertIsNotNone(choice_by_id(recorder, "closing_marker"))
        engine.commit_decision(recorder, proposal(recorder, option="closing_marker"), "llm")

        target = turn_for(engine, "c4")
        engine.commit_decision(target, proposal(target, option="move:lab"), "llm")
        recorder = turn_for(engine, "c1")
        self.assertIsNone(choice_by_id(recorder, "closing_marker"))
        ask = choice_by_id(recorder, "ask_source")
        self.assertEqual(ask["required_belief_ids"], [recorder["beliefs"][0]["belief_id"]])
        self.assertNotIn("posted_notice", ask["description"])
        action = proposal(recorder, option="ask_source")
        engine.commit_decision(recorder, action, "llm")

        self.assertIsNone(choice_by_id(turn_for(engine, "c1"), "ask_source"))

    def test_square_gates_can_each_block_an_otherwise_valid_candidate(self):
        def context_for(scenario):
            engine = start_branch(Engine(scenario, 7, "live", log_dir=None))
            first = engine.prepare_step()
            engine.commit_decision(first, proposal(first, kind="wait"), "llm")
            speaker = engine.prepare_step()
            engine.commit_decision(speaker, proposal(speaker, kind="share", target="c1"), "llm")
            return turn_for(engine, "c1")

        original = rumor_scenario()
        control = context_for(original)
        self.assertIsNotNone(choice_by_id(control, "ask_source"))
        for key, value in (("min_confidence", .99), ("kind", "observed"), ("permission", False),
                           ("evidence", False), ("through_turn", 5), ("unseen_tone", "neutral")):
            with self.subTest(key=key):
                scenario = deepcopy(original)
                conditions = scenario["branch"]["actions"][0]["conditions"]
                if key == "permission":
                    scenario["characters"][0]["tags"] = []
                elif key == "evidence":
                    scenario["branch"]["evidence"][0]["known"] = False
                elif key == "through_turn":
                    conditions.update(from_turn=1, through_turn=value)
                elif key == "unseen_tone":
                    conditions["beliefs"][0]["claim"]["tone"] = value
                else:
                    conditions["beliefs"][0][key] = value
                self.assertIsNone(choice_by_id(context_for(scenario), "ask_source"))

    def test_preferences_distinguish_equal_mean_traits_and_expose_factors(self):
        scenario = technical_fixture()
        scenario["branch"]["decision_preferences"] = {"verify": {"fixture_care": 1}}
        scenario["branch"]["allowed_action_types"] = ["wait", "share", "verify"]
        scenario["branch"]["actions"] = []
        scenario["branch"]["evidence"][0].update(holder="c1", available_tick=0)
        scenario["characters"][0]["base_traits"]["fixture_energy"] = .1
        quick = scenario["main"]["nodes"][0]["options_by_player"]["c1"][1]
        quick["trait_delta"]["fixture_energy"] = .7

        original = start_branch(Engine(scenario, 7, "rules", log_dir=None))
        ctx = original.prepare_step()
        self.assertEqual(rule_decide(ctx)["selected_option_id"].split(":")[0], "verify")
        self.assertEqual(rule_decide(ctx)["trait_keys"], ["fixture_care"])
        original.commit_decision(ctx, rule_decide(ctx), "rules")
        expected = rule_scores(ctx)
        self.assertEqual(original.lens_character("c1")["latest_decision"]["rule_scores"], expected)

        lower = start_branch(Engine(scenario, 7, "rules", log_dir=None), "quick").prepare_step()
        self.assertAlmostEqual(sum(lower["character"]["traits"].values()), sum(ctx["character"]["traits"].values()))
        self.assertEqual({a["option_id"] for a in ctx["allowed_actions"]},
                         {a["option_id"] for a in lower["allowed_actions"]})
        self.assertEqual(rule_decide(lower)["selected_option_id"].split(":")[0], "share")

    def test_invalid_conditions_and_preferences_rejected(self):
        for bad in (
            {"known_evidence": ["unknown_id"]}, {"target_present": "yes"},
            {"from_turn": 6, "through_turn": 2}, {"beliefs": []},
            {"beliefs": [{"claim": {"unrecognized_slot": "value"}}]},
            {"beliefs": [{"claim": {"time": -1}}]},
        ):
            with self.subTest(bad=bad):
                scenario = rumor_scenario()
                scenario["branch"]["actions"][0]["conditions"] = bad
                with self.assertRaises(EngineError):
                    validate_scenario(scenario)
        scenario = rumor_scenario()
        scenario["branch"]["decision_preferences"] = {"share": {"missing_trait": 1}}
        with self.assertRaises(EngineError):
            validate_scenario(scenario)
