"""Regression checks for malformed payloads and strengthened boundary schemas."""
import tempfile
import unittest

from engine import Engine, EngineError, rule_decide
from engine.fixtures import start_branch, technical_fixture
from engine.models import DecisionProposal, validate_scenario
from engine.schemas import SCHEMAS


def mutate(scenario, path, value):
    for part in path[:-1]:
        scenario = scenario[part]
    scenario[path[-1]] = value


class MalformedContractTests(unittest.TestCase):
    def test_invalid_scenario_references_raise_engine_error(self):
        cases = [
            (("locations", 0), {"location_id": "lab", "neighbors": [[]]}),
            (("player_character_ids", 0), []),
            (("characters", 0, "location"), {}),
            (("main", "start_node_id"), []),
            (("main", "nodes", 0, "next_node_id"), {}),
            (("main", "nodes", 0, "required_players", 0), {}),
            (("branch", "observations", 0, "fact_id"), []),
            (("branch", "observations", 0, "holder"), {}),
            (("branch", "observations", 0, "slots"), ["actor", "act", "object", []]),
            (("branch", "observations", 0, "slots"), ["actor", "act", "object", "object"]),
            (("branch", "evidence", 0, "place"), []),
            (("branch", "allowed_action_types", 0), {}),
            (("branch", "end_condition"), {"type": "all_informed", "fact_id": []}),
            (("branch", "actions", 0, "actor"), []),
            (("branch", "actions", 0, "place"), {}),
            (("distortion_params", "infer_values"), {"place": [[]]}),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                scenario = technical_fixture()
                mutate(scenario, path, value)
                with self.assertRaises(EngineError):
                    validate_scenario(scenario)

    def test_scenario_rejects_values_that_do_not_fit_runtime_types(self):
        cases = [
            (("characters", 0, "traits"), {"fixture_care": False, "fixture_energy": .5}),
            (("characters", 0, "base_traits", "fixture_care"), 10 ** 309),
            (("branch", "actions", 0, "requires_belief"), []),
            (("branch", "actions", 0, "requires_belief"), {}),
            (("branch", "actions", 0, "requires_belief"), {"slot": "intensity", "equals": True}),
            (("branch", "actions", 0, "requires_belief"), {"slot": "tone", "equals": []}),
            (("distortion_params", "infer_values"), {"intent": ["x" * 161]}),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                scenario = technical_fixture()
                if path == ("characters", 0, "traits"):
                    scenario["characters"][0]["base_traits"]["fixture_care"] = 0
                mutate(scenario, path, value)
                with self.assertRaises(EngineError):
                    validate_scenario(scenario)

    def test_valid_missing_slot_guard_and_sparse_claim_load(self):
        scenario = technical_fixture()
        scenario["branch"]["facts"][0]["claim"].pop("intent")
        scenario["branch"]["actions"][0]["requires_belief"] = {"slot": "intent", "equals": None}
        normalized = validate_scenario(scenario)
        self.assertIsNone(normalized["branch"]["facts"][0]["claim"]["intent"])

    def test_huge_score_falls_back_once_and_never_executes_rejected_proposal(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = start_branch(Engine(technical_fixture(), 7, "live", log_dir=folder))
            context = engine.prepare_step()
            invalid = rule_decide(context)
            invalid["judgments"] = [{"about": "c1", "stance": "suspect", "score": 10 ** 309, "basis": []}]
            with self.assertRaises(EngineError) as raised:
                DecisionProposal.model_validate(invalid)
            self.assertEqual(raised.exception.code, "invalid_number")
            events = engine.commit_decision(context, invalid, "llm")
            decisions = [event["payload"] for event in events if event["type"] == "decision"]
            self.assertEqual([record["attempt"] for record in decisions], [1, 2])
            self.assertIsNone(decisions[0]["executed_action_id"])
            self.assertEqual(decisions[0]["rejection_reason"], "invalid_number")
            self.assertEqual(decisions[1]["decision_source"], "rules")
            self.assertEqual(sum(event["type"] == "action" for event in events), 1)
            self.assertEqual(engine.mode, "rules")

    def test_unpaired_surrogate_falls_back_before_journaling(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = start_branch(Engine(technical_fixture(), 7, "live", log_dir=folder))
            context = engine.prepare_step()
            invalid = {**rule_decide(context), "explanation": "\ud800"}
            events = engine.commit_decision(context, invalid, "llm")
            fallback = next(event["payload"] for event in events if event["type"] == "llm_fallback")
            self.assertEqual(fallback["reason"], "invalid_json")
            self.assertEqual(engine.mode, "rules")

    def test_rules_can_report_every_trait_in_a_valid_large_schema(self):
        scenario = technical_fixture()
        for index in range(100):
            key = f"test_trait_{index}"
            scenario["trait_schema"].append({"key": key, "name": key, "description": key})
            for character in scenario["characters"]:
                character["base_traits"][key] = .5
        engine = start_branch(Engine(scenario, 7, "live", log_dir=None))
        context = engine.prepare_step()
        events = engine.fail_decision(context, "timeout")
        accepted = next(event["payload"] for event in events if event["type"] == "decision"
                        and event["payload"]["validation_status"] == "accepted")
        self.assertEqual(len(accepted["proposal"]["trait_keys"]), 102)


class OutputSchemaTests(unittest.TestCase):
    def test_lens_and_chain_records_have_typed_required_fields(self):
        lens = SCHEMAS["LensView"]["properties"]
        chain = SCHEMAS["ChainView"]["properties"]
        self.assertIn("branch_start_traits", lens["char"]["required"])
        self.assertIn("requested_delta", lens["trait_changes"]["items"]["required"])
        self.assertIn("label", lens["own_choices"]["items"]["required"])
        self.assertIn("score", lens["judgments"]["items"]["required"])
        self.assertIn("executed_action_id", lens["latest_decision"]["anyOf"][0]["required"])
        self.assertIn("status", lens["next_action"]["anyOf"][0]["required"])
        self.assertIn("visible_slots", chain["initial_observations"]["items"]["required"])
        hop = chain["hops"]["items"]
        self.assertFalse(hop["additionalProperties"])
        self.assertIn("op", hop["properties"]["diff"]["items"]["required"])
        self.assertIn("factors", hop["properties"]["ops_applied"]["items"]["required"])
        self.assertIn("claim", chain["corrections"]["items"]["properties"]["after"]["required"])

    def test_contract_extensions_are_typed_and_optional(self):
        snapshot = SCHEMAS["Snapshot"]
        self.assertIn("resources", snapshot["properties"])
        self.assertNotIn("resources", snapshot["required"])
        event = SCHEMAS["Event"]
        fallback = event["allOf"][0]["then"]["properties"]["payload"]
        self.assertIn({"type": "null"}, fallback["properties"]["elapsed_ms"]["anyOf"])
        self.assertNotIn("elapsed_ms", fallback["required"])
        experiences = SCHEMAS["DecisionContext"]["properties"]["recent_experiences"]["items"]["oneOf"]
        action = next(item for item in experiences if item["properties"]["kind"] == {"const": "action"})
        for field in ("option_id", "target"):
            self.assertIn(field, action["properties"])
            self.assertNotIn(field, action["required"])
        memory = next(item for item in experiences if item["properties"]["kind"] == {"const": "main_observation"})
        self.assertIn("epistemic_status", memory["required"])
        trait = SCHEMAS["DecisionContext"]["properties"]["trait_schema"]["items"]
        self.assertEqual(set(trait["required"]), {"key", "name", "description"})
        self.assertNotIn("experiences", SCHEMAS["LensView"]["required"])
