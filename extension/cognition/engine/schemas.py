"""JSON Schema Draft 2020-12 for public request/response boundaries."""
from copy import deepcopy
from dataclasses import fields

from .models import Claim, DATE_COARSE, DATE_EXACT, EXPRESSION_SLOTS, MAX_ID_LENGTH
from .params import OPS

ID = {"type": "string", "minLength": 1, "maxLength": MAX_ID_LENGTH}
STRING = {"type": "string"}
NUMBER = {"type": "number"}
TICK = {"type": "integer", "minimum": 0}
ATTEMPT = {"type": "integer", "minimum": 1}
UNIT = {"type": "number", "minimum": 0, "maximum": 1}
DELTA = {"type": "number", "minimum": -1, "maximum": 1}


def obj(properties, required=None, extra=False, *, optional=()):
    return {"type": "object", "properties": deepcopy(properties),
            "required": [key for key in properties if key not in optional] if required is None else required,
            "additionalProperties": extra}


def array(items, **limits):
    return {"type": "array", "items": items, **limits}


def nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


NULL_ID = nullable(ID)
IDS = array(ID)
TRAITS = {"type": "object", "minProperties": 1, "propertyNames": ID, "additionalProperties": UNIT}
TRAIT_WEIGHTS = {"type": "object", "propertyNames": ID, "additionalProperties": DELTA}
PHASE = {"enum": ["waiting", "main", "branch", "finished"]}
MODE = {"enum": ["live", "rules"]}
ACTION_TYPE = {"enum": ["wait", "share", "verify", "move", "act", "finish"]}
DECISION_SOURCE = {"enum": ["llm", "rules", "replay"]}


DATE = {"type": "string", "pattern": f"^(?:{DATE_EXACT.pattern}|{DATE_COARSE.pattern})$"}
CLAIM = obj({"actor": ID, "act": ID, "object": ID, "place": NULL_ID,
             "time": nullable({"anyOf": [TICK, DATE]}), "intent": NULL_ID,
             "certainty": {"enum": ["seen", "heard", "guess"]},
             "intensity": {"type": "integer", "enum": [0, 1, 2]},
             "tone": {"enum": ["neutral", "negative", "strong_negative"]},
             **{slot: {"enum": ["tentative", "asserted"]} for slot in EXPRESSION_SLOTS}}, optional=EXPRESSION_SLOTS)
JUDGMENT_FIELDS = {"about": ID, "stance": {"enum": ["trust", "neutral", "suspect"]}, "score": UNIT, "basis": IDS}
JUDGMENT = obj(JUDGMENT_FIELDS)
JUDGMENT_RECORD = obj({"judgment_id": ID, "holder": ID, **JUDGMENT_FIELDS, "decision_id": ID, "tick": TICK})
PROPOSAL = obj({"selected_option_id": ID, "judgments": array(JUDGMENT, maxItems=20),
                "basis": array(ID, maxItems=100), "trait_keys": IDS,
                "explanation": {"type": "string", "maxLength": 1000}})
BELIEF = obj({"belief_id": ID, "holder": ID, "claim": CLAIM, "kind": {"enum": ["observed", "heard", "inferred"]},
              "source_msg": NULL_ID, "source_char": NULL_ID, "depth": {"type": "integer", "minimum": 0},
              "confidence": UNIT, "trust_in_source": UNIT, "status": {"enum": ["active", "superseded"]},
              "created_tick": {"type": "integer", "minimum": 0}, "updated_tick": {"type": "integer", "minimum": 0}})
ACTION = obj({"option_id": ID, "type": ACTION_TYPE, "target": NULL_ID,
              "place": NULL_ID, "source_belief": NULL_ID, "description": STRING,
              "required_belief_ids": array(ID, minItems=1, maxItems=21, uniqueItems=True),
              "trait_weights": TRAIT_WEIGHTS},
             optional=("required_belief_ids", "trait_weights"))
CHARACTER_CONTEXT = obj({"char_id": ID, "name": {"type": "string"}, "role": {"type": "string"},
                         "persona_zh": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}},
                         "traits": TRAITS, "location": ID})
ACTION_RESULTS = [
    obj({"waited": {"const": True}}),
    obj({"msg_id": ID, "listener_belief": ID}, optional=("listener_belief",)),
    obj({"evidence_id": ID, "belief_id": ID}),
    obj({"before": ID, "after": ID}),
    obj({"resource": ID, "before": NUMBER, "after": NUMBER}),
    obj({"completed": {"const": True}}),
]
TRAIT_DEFINITION = obj({"key": ID, "name": STRING, "description": STRING, "low": STRING, "high": STRING},
                       extra=True, optional=("low", "high"))
MAIN_OBSERVATION = obj({
    "kind": {"const": "main_observation"}, "observation_id": ID, "holder": ID, "node_id": NULL_ID,
    "text": {"type": "string", "minLength": 1, "maxLength": 10000},
    "epistemic_status": {"const": "presented_content_not_verified_truth"}, "tick": TICK,
})
EXPERIENCE = {"oneOf": [
    obj({"kind": {"const": "choice"}, "choice_id": ID, "label": STRING, "before": TRAITS, "after": TRAITS}),
    obj({"kind": {"const": "observation"}, "observation_id": ID, "claim": CLAIM, "main_observation_id": ID},
        optional=("main_observation_id",)),
    MAIN_OBSERVATION,
    obj({"kind": {"const": "message"}, "msg_id": ID, "from": ID, "claim": CLAIM}),
    obj({"kind": {"const": "action"}, "action_id": ID, "type": ACTION_TYPE,
         "option_id": ID, "target": NULL_ID, "result": {"oneOf": ACTION_RESULTS}},
        optional=("option_id", "target")),
]}
CONTEXT = obj({"run_id": ID, "revision": {"type": "integer", "minimum": 0}, "decision_id": ID,
               "manual": {"type": "boolean"}, "phase": {"const": "branch"}, "character": CHARACTER_CONTEXT,
               "trait_schema": array(TRAIT_DEFINITION, minItems=1),
               "beliefs": array(BELIEF), "judgments": array(JUDGMENT_RECORD), "recent_experiences": array(EXPERIENCE),
               "known_relations": {"type": "object", "additionalProperties": UNIT},
               "allowed_actions": array(ACTION, minItems=1),
               "decision_preferences": {"type": "object",
                   "propertyNames": ACTION_TYPE,
                   "additionalProperties": TRAIT_WEIGHTS}},
              optional=("trait_schema", "decision_preferences"))
CHOICE = obj({"run_id": ID, "request_id": ID, "player_id": ID, "node_id": ID, "option_id": ID,
              "expected_revision": {"type": "integer", "minimum": 0}})
EVENT = obj({"run_id": ID, "seq": {"type": "integer", "minimum": 1}, "revision": {"type": "integer", "minimum": 0},
             "tick": {"type": "integer", "minimum": 0}, "phase": {"enum": ["waiting", "main", "branch", "finished"]},
             "mode": {"enum": ["live", "rules"]}, "llm_used": {"type": "boolean"},
             "type": {"enum": ["phase_change", "player_ready", "player_choice", "trait_change", "handoff", "observe",
                               "message", "belief_change", "judgment", "decision", "action", "correction", "llm_fallback", "control"]},
             "payload": {"type": "object"}})
FALLBACK_PAYLOAD = obj({"decision_id": ID, "attempt": ATTEMPT, "reason": ID,
                        "before": MODE, "after": MODE,
                        "elapsed_ms": nullable(TICK)}, optional=("elapsed_ms",))
EVENT["allOf"] = [{
    "if": {"properties": {"type": {"const": "llm_fallback"}}},
    "then": {"properties": {"payload": FALLBACK_PAYLOAD}},
}]
SNAPSHOT = obj({
    "run_id": ID, "revision": {"type": "integer", "minimum": 0}, "seq": {"type": "integer", "minimum": 0},
    "tick": {"type": "integer", "minimum": 0}, "phase": PHASE, "paused": {"type": "boolean"},
    "mode": {"enum": ["live", "rules"]}, "llm_ok": {"type": ["boolean", "null"]},
    "decision_pending": {"type": ["object", "null"]}, "required_players": {"const": 2},
    "players": {"type": "array", "items": obj({"player_id": ID, "char_id": ID,
                "ready": {"type": "boolean"}, "choice_submitted": {"type": "boolean"}})},
    "characters": {"type": "array", "minItems": 5, "maxItems": 5, "items": obj({
        "char_id": ID, "name": {"type": "string"}, "owner_player_id": NULL_ID, "controller": ID,
        "location": ID, "action_now": {"type": ["object", "null"]}})},
    "main_node_id": NULL_ID, "pending_players": IDS, "new_events": {"type": "array", "items": EVENT},
    "resources": {"type": "object", "additionalProperties": NUMBER},
}, optional=("resources",))
CURRENT_CHOICE = obj({"run_id": ID, "revision": {"type": "integer", "minimum": 0}, "phase": {"const": "main"},
                      "node_id": ID, "prompt": {"type": "string"}, "options": {"type": "array", "items": obj({
                          "option_id": ID, "label": {"type": "string"}})},
                      "submitted": {"type": "boolean"}, "waiting_for_players": IDS})
LENS_BELIEF = deepcopy(BELIEF)
LENS_BELIEF["properties"]["claim_text"] = {"type": "string"}
LENS_BELIEF["required"].append("claim_text")
LENS_CHARACTER = obj({
    **CHARACTER_CONTEXT["properties"], "base_traits": TRAITS, "branch_start_traits": nullable(TRAITS),
    "owner_player_id": NULL_ID, "controller": ID,
})
TRAIT_CHANGE = obj({"change_id": ID, "char_id": ID, "choice_id": ID, "before": TRAITS, "after": TRAITS,
                    "requested_delta": {"type": "object", "propertyNames": ID, "additionalProperties": DELTA},
                    "tick": TICK})
OWN_CHOICE = obj({"choice_id": ID, "run_id": ID, "player_id": ID, "char_id": ID, "node_id": ID,
                  "option_id": ID, "request_id": ID, "tick": TICK, "label": STRING})
LATEST_DECISION = obj({
    "decision_id": ID, "attempt": ATTEMPT, "actor": ID, "context_revision": TICK, "traits_used": TRAITS,
    "belief_ids_used": IDS, "allowed_option_ids": IDS, "proposal": nullable(PROPOSAL),
    "decision_source": DECISION_SOURCE, "explanation_source": {"enum": ["llm", "template", "llm_from_state"]},
    "validation_status": {"enum": ["accepted", "rejected", "stale"]},
    "rejection_reason": NULL_ID, "executed_action_id": NULL_ID, "tick": TICK,
    "decision_input_summary": obj({"traits": TRAITS, "belief_ids": IDS, "allowed_option_ids": IDS}),
    "candidate_requirements": {"type": "object", "propertyNames": ID, "additionalProperties": IDS},
    "candidate_trait_weights": {"type": "object", "propertyNames": ID, "additionalProperties": TRAIT_WEIGHTS},
    "rule_scores": array(obj({"option_id": ID, "score": NUMBER,
                              "factors": {"type": "object", "additionalProperties": NUMBER}})),
}, optional=("decision_input_summary", "candidate_requirements", "candidate_trait_weights", "rule_scores"))
LATEST_DECISION["allOf"] = [{
    "if": {"properties": {"validation_status": {"enum": ["rejected", "stale"]}}},
    "then": {"properties": {"executed_action_id": {"type": "null"}}},
}]
NEXT_ACTION = obj({
    "action_id": ID, "actor": ID, "type": ACTION_TYPE, "target": NULL_ID, "place": NULL_ID,
    "source_belief": NULL_ID, "because": IDS, "decision_id": ID, "decision_source": DECISION_SOURCE,
    "tick": TICK, "status": {"enum": ["planned", "executed", "cancelled"]},
    "result": {"oneOf": [*ACTION_RESULTS, obj({})]},
})

CLAIM_SLOT = {"enum": [field.name for field in fields(Claim)]}
SLOT_VALUE = {"type": ["string", "integer", "null"]}
OBSERVATION_GAP = obj({"slot": CLAIM_SLOT, "before": SLOT_VALUE, "after": SLOT_VALUE})
INITIAL_OBSERVATION = obj({
    "observation_id": ID, "holder": ID, "fact_id": ID, "tick": TICK, "claim": CLAIM,
    "visible_slots": array(CLAIM_SLOT, uniqueItems=True), "initial": {"const": True},
    "evidence_id": NULL_ID, "gaps": array(OBSERVATION_GAP),
    "main_observation_id": ID, "origin_id": ID,
}, optional=("main_observation_id", "origin_id"))
DISTORTION_OP = {"enum": list(OPS)}
DIFF = obj({**OBSERVATION_GAP["properties"], "op": DISTORTION_OP, "p": UNIT})
FACTOR = obj({"name": {"type": "string", "minLength": 1}, "value": UNIT, "weight": DELTA, "contribution": DELTA})
OPERATION = obj({"op": DISTORTION_OP, "p": UNIT, "roll": nullable(UNIT), "applied": {"type": "boolean"},
                 "slot": nullable(CLAIM_SLOT), "before": SLOT_VALUE, "after": SLOT_VALUE, "factors": array(FACTOR),
                 "applicable": {"type": "boolean"},
                 "level": {"enum": ["not_applicable", "preserved", "partial", "complete"]},
                 "severity_p": UNIT, "severity_roll": nullable(UNIT)},
                optional=("applicable", "level", "severity_p", "severity_roll"))
HOP = obj({
    "msg_id": ID, "tick": TICK, "from": ID, "to": ID, "root_fact": ID, "parent_msg": NULL_ID,
    "source_belief": ID, "claim": CLAIM, "claim_text": STRING, "ops_applied": array(OPERATION),
    "channel": {"enum": ["told", "overheard", "player_dialog"]},
    "text": STRING, "text_source": {"enum": ["llm", "template"]}, "decision_id": ID,
    "diff": array(DIFF), "listener_belief": ID,
    "distortion_inputs": obj({key: UNIT for key in ("A", "B", "C", "G", "q", "x")}),
}, optional=("distortion_inputs",))
EVIDENCE_REF = obj({"kind": {"enum": ["observation", "msg"]}, "id": ID})
CORRECTION_STATE = obj({"claim": CLAIM, "confidence": UNIT})
CORRECTION = obj({"corr_id": ID, "holder": ID, "belief_id": ID, "before": CORRECTION_STATE,
                  "after": CORRECTION_STATE, "evidence": EVIDENCE_REF, "tick": TICK,
                  "verified_slots": array(CLAIM_SLOT, uniqueItems=True)}, optional=("verified_slots",))
LENS_CHANGE = obj(EVENT["properties"])
LENS_CHANGE["oneOf"] = [
    {"properties": {"type": {"const": kind}, "payload": payload}}
    for kind, payload in {
        "trait_change": TRAIT_CHANGE,
        "judgment": JUDGMENT_RECORD,
        "correction": CORRECTION,
        "phase_change": obj({"before": PHASE, "after": PHASE, "node_id": NULL_ID, "choice_id": NULL_ID}),
        "belief_change": obj({"char_id": ID, "belief_id": ID, "before": nullable(BELIEF),
                              "after": BELIEF, "trigger": EVIDENCE_REF, "reason": ID}, optional=("reason",)),
    }.items()
]
LENS = obj({"run_id": ID, "phase": PHASE, "char": LENS_CHARACTER,
            "trait_changes": array(TRAIT_CHANGE), "own_choices": array(OWN_CHOICE),
            "beliefs": array(LENS_BELIEF), "judgments": array(JUDGMENT_RECORD), "experiences": array(EXPERIENCE),
            "latest_decision": nullable(LATEST_DECISION), "next_action": nullable(NEXT_ACTION),
            "recent_changes": array(LENS_CHANGE)}, optional=("experiences",))
CHAIN = obj({"run_id": ID, "fact": nullable(obj({"fact_id": ID, "tick": TICK, "claim": CLAIM}, extra=True)),
             "initial_observations": array(INITIAL_OBSERVATION), "hops": array(HOP), "corrections": array(CORRECTION),
             "main_claim_id": ID, "main_observations": array(MAIN_OBSERVATION, minItems=1)},
            optional=("main_claim_id", "main_observations"))
CHAIN["allOf"] = [{
    "if": {"properties": {"fact": {"type": "null"}}},
    "then": {"required": ["main_claim_id", "main_observations"]},
    "else": {"not": {"anyOf": [{"required": ["main_claim_id"]}, {"required": ["main_observations"]}]}},
}]
SCHEMAS = {name: {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": name, **value}
           for name, value in {"Claim": CLAIM, "Belief": BELIEF, "ChoiceSubmission": CHOICE,
                               "DecisionContext": CONTEXT, "DecisionProposal": PROPOSAL,
                               "AllowedAction": ACTION, "Event": EVENT, "Snapshot": SNAPSHOT,
                               "CurrentChoice": CURRENT_CHOICE, "LensView": LENS, "ChainView": CHAIN}.items()}
