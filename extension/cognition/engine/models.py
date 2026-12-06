"""JSON models and runtime validation, implemented with the standard library.

Public boundaries use dictionaries; internal records remain JSON serializable.
Scenario configuration extensions are described in examples/scenario.fixture.json.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, fields
import json
import math
import re
from pathlib import Path
from typing import Any


MAX_ID_LENGTH = 160
DATE_EXACT = re.compile(r"exact:([A-Za-z0-9_-]{1,100}):(0|[+-][1-9][0-9]{0,8})")
DATE_COARSE = re.compile(r"(?:after|before):[A-Za-z0-9_-]{1,100}")
EXPRESSION_SLOTS = ("place_expression", "time_expression", "intent_expression")


class EngineError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}


def require(condition: bool, code: str, message: str) -> None:
    if not condition:
        raise EngineError(code, message)


def number(value: Any, label: str, low: float | None = None,
           high: float | None = None) -> float:
    require(type(value) in (int, float), "invalid_number", f"{label}: finite number required")
    try:
        result = float(value)
    except OverflowError as exc:
        raise EngineError("invalid_number", f"{label}: non-finite number") from exc
    require(math.isfinite(result), "invalid_number", f"{label}: non-finite number")
    require(low is None or value >= low, "invalid_number", f"{label}: below {low}")
    require(high is None or value <= high, "invalid_number", f"{label}: above {high}")
    return result


def integer(value: Any, label: str, low: int = 0) -> int:
    require(type(value) is int and value >= low, "invalid_integer", f"{label}: integer >= {low} required")
    return value


def identifier(value: Any, label: str) -> str:
    require(isinstance(value, str) and 0 < len(value) <= MAX_ID_LENGTH,
            "invalid_id", f"{label}: nonempty string <={MAX_ID_LENGTH} required")
    return value


def json_copy(value: Any) -> Any:
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        return json.loads(encoded)
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise EngineError("invalid_json", "UTF-8 JSON-compatible finite values required") from exc


def _validate_claim_value(slot: str, value: Any) -> None:
    label = f"claim.{slot}"
    if slot in ("actor", "act", "object") or (slot in ("place", "intent") and value is not None):
        identifier(value, label)
    elif slot == "time" and value is not None:
        if isinstance(value, str):
            require(DATE_EXACT.fullmatch(value) or DATE_COARSE.fullmatch(value), "invalid_claim", label)
        else:
            integer(value, label)
    elif slot in EXPRESSION_SLOTS:
        require(value in ("tentative", "asserted"), "invalid_claim", label)
    elif slot == "certainty":
        require(value in ("seen", "heard", "guess"), "invalid_claim", label)
    elif slot == "intensity":
        require(type(value) is int and value in (0, 1, 2), "invalid_claim", label)
    elif slot == "tone":
        require(value in ("neutral", "negative", "strong_negative"), "invalid_claim", label)


class Record:
    def to_dict(self) -> dict:
        return deepcopy(asdict(self))

    def model_dump(self) -> dict:
        return self.to_dict()


@dataclass
class Claim(Record):
    actor: str
    act: str
    object: str
    place: str | None = None
    time: int | str | None = None
    intent: str | None = None
    certainty: str = "heard"
    intensity: int = 0
    tone: str = "neutral"
    place_expression: str | None = None
    time_expression: str | None = None
    intent_expression: str | None = None

    def to_dict(self) -> dict:
        values = super().to_dict()
        for slot in EXPRESSION_SLOTS:
            if values[slot] is None:
                values.pop(slot)
        return values

    @classmethod
    def model_validate(cls, data: dict) -> Claim:
        require(isinstance(data, dict), "invalid_claim", "claim must be an object")
        require(not set(data) - {f.name for f in fields(cls)}, "invalid_claim", "unknown claim field")
        require({"actor", "act", "object"} <= data.keys(), "invalid_claim", "missing required claim slots")
        for slot, value in data.items():
            _validate_claim_value(slot, value)
        for slot in EXPRESSION_SLOTS:
            if slot in data:
                require(data.get(slot.removesuffix("_expression")) not in (None, "unknown"), "invalid_claim", slot)
        return cls(**data)


@dataclass
class TraitSchema(Record):
    key: str
    name: str
    description: str


@dataclass
class Character(Record):
    char_id: str
    name: str
    role: str
    persona_zh: str
    tags: list[str]
    base_traits: dict
    traits: dict
    branch_start_traits: dict | None
    owner_player_id: str | None
    controller: str
    location: str


@dataclass
class Fact(Record):
    fact_id: str
    tick: int
    claim: dict


@dataclass
class Belief(Record):
    belief_id: str
    holder: str
    claim: dict
    kind: str
    source_msg: str | None
    source_char: str | None
    depth: int
    confidence: float
    trust_in_source: float
    status: str
    created_tick: int
    updated_tick: int


@dataclass
class Message(Record):
    msg_id: str
    tick: int
    root_fact: str
    parent_msg: str | None
    source_belief: str
    claim: dict
    ops_applied: list[dict]
    channel: str
    text: str
    text_source: str
    decision_id: str
    # 'from' is reserved in Python; convert explicitly in to_dict.
    sender: str
    to: str

    def to_dict(self) -> dict:
        data = asdict(self)
        data["from"] = data.pop("sender")
        return deepcopy(data)


@dataclass
class DecisionProposal(Record):
    selected_option_id: str
    judgments: list[dict]
    basis: list[str]
    trait_keys: list[str]
    explanation: str

    @classmethod
    def model_validate(cls, data: dict) -> DecisionProposal:
        keys = {f.name for f in fields(cls)}
        require(type(data) is dict and set(data) == keys, "invalid_proposal", "proposal fields must match schema")
        identifier(data["selected_option_id"], "selected_option_id")
        require(isinstance(data["explanation"], str) and len(data["explanation"]) <= 1000,
                "invalid_proposal", "explanation must be <=1000 characters")
        require(isinstance(data["basis"], list) and len(data["basis"]) <= 100,
                "invalid_proposal", "basis: at most 100 items")
        require(isinstance(data["trait_keys"], list), "invalid_proposal", "trait_keys: list required")
        for key in ("basis", "trait_keys"):
            for item in data[key]:
                identifier(item, key)
        require(isinstance(data["judgments"], list) and len(data["judgments"]) <= 20,
                "invalid_proposal", "judgments: at most 20")
        for judgment in data["judgments"]:
            require(type(judgment) is dict and set(judgment) == {"about", "stance", "score", "basis"},
                    "invalid_proposal", "judgment fields")
            identifier(judgment["about"], "judgment.about")
            require(judgment["stance"] in ("trust", "neutral", "suspect"), "invalid_proposal", "stance")
            number(judgment["score"], "judgment.score", 0, 1)
            require(isinstance(judgment["basis"], list), "invalid_proposal", "judgment.basis")
            for item in judgment["basis"]:
                identifier(item, "judgment.basis")
        return cls(**json_copy(data))


def _unique(items: list, key: str, label: str) -> dict:
    require(isinstance(items, list) and all(isinstance(x, dict) for x in items), "invalid_scenario", label)
    ids = [identifier(x.get(key), label + "." + key) for x in items]
    require(len(ids) == len(set(ids)), "invalid_scenario", f"duplicate {label} ids")
    return dict(zip(ids, items))


def _unique_refs(values: Any, allowed) -> bool:
    return (isinstance(values, list) and all(isinstance(item, str) and item in allowed for item in values)
            and len(values) == len(set(values)))


def _validate_action_conditions(action: dict, chars: dict, evidence: dict, claim_slots: set) -> None:
    conditions = action["conditions"]
    require(isinstance(conditions, dict) and conditions and set(conditions) <= {
        "beliefs", "known_evidence", "target_known", "target_present", "required_tags",
        "from_turn", "through_turn", "once",
    }, "invalid_scenario", "action conditions")
    for key in ("target_known", "target_present", "once"):
        if key in conditions:
            require(type(conditions[key]) is bool, "invalid_scenario", f"conditions.{key}")
    if conditions.get("target_known") or conditions.get("target_present"):
        require(action.get("target") in chars, "invalid_scenario", "conditions require a character target")
    for key in ("from_turn", "through_turn"):
        if key in conditions:
            integer(conditions[key], f"conditions.{key}", 1)
    require(conditions.get("through_turn", conditions.get("from_turn", 1)) >= conditions.get("from_turn", 1),
            "invalid_scenario", "invalid action turn window")
    if "known_evidence" in conditions:
        require(_unique_refs(conditions["known_evidence"], evidence) and conditions["known_evidence"],
                "invalid_scenario", "conditions.known_evidence references")
    if "required_tags" in conditions:
        tags = conditions["required_tags"]
        require(isinstance(tags, list) and tags and all(isinstance(tag, str) and tag for tag in tags)
                and len(set(tags)) == len(tags), "invalid_scenario", "conditions.required_tags")
    if "beliefs" in conditions:
        beliefs = conditions["beliefs"]
        require(isinstance(beliefs, list) and 1 <= len(beliefs) <= 20,
                "invalid_scenario", "conditions.beliefs must contain 1–20 requirements")
        for item in beliefs:
            require(isinstance(item, dict) and set(item) <= {"claim", "kind", "min_confidence"},
                    "invalid_scenario", "invalid belief requirement")
            slots = item.get("claim")
            require(isinstance(slots, dict) and slots and set(slots) <= claim_slots,
                    "invalid_scenario", "invalid belief requirement claim")
            for key, value in slots.items():
                _validate_claim_value(key, value)
            if "kind" in item:
                require(item["kind"] in ("observed", "heard", "inferred"),
                        "invalid_scenario", "invalid belief requirement kind")
            number(item.get("min_confidence", 0), "belief requirement min_confidence", 0, 1)


def validate_scenario(raw: dict) -> dict:
    """Validate before constructing an engine; never evaluate executable config."""
    from .params import validate_params

    require(isinstance(raw, dict), "invalid_scenario", "scenario must be an object")
    s = json_copy(raw)
    identifier(s.get("scenario_id"), "scenario_id")
    require(s.get("required_players") == 2 and type(s.get("required_players")) is int,
            "invalid_scenario", "v1 requires two players")
    traits = _unique(s.get("trait_schema"), "key", "trait_schema")
    claim_slots = {field.name for field in fields(Claim)}
    require(bool(traits), "invalid_scenario", "trait_schema is empty")
    for trait in traits.values():
        require(all(isinstance(trait.get(k), str) for k in ("name", "description")), "invalid_scenario", "trait labels")
    locations = s.get("locations")
    require(isinstance(locations, list), "invalid_scenario", "locations: list required")
    require(all(isinstance(x, (str, dict)) for x in locations), "invalid_scenario", "location must be string/object")
    location_ids = [identifier(x if isinstance(x, str) else x.get("location_id"), "location_id")
                    for x in locations]
    loc_ids = set(location_ids)
    require(bool(loc_ids) and len(location_ids) == len(loc_ids), "invalid_scenario", "locations empty/duplicate")
    for loc in locations:
        if isinstance(loc, dict):
            neighbors = loc.get("neighbors", [])
            require(_unique_refs(neighbors, loc_ids), "invalid_scenario", "unknown/duplicate location neighbor")
    chars = _unique(s.get("characters"), "char_id", "characters")
    require(len(chars) == 5, "invalid_scenario", "exactly five characters required")
    playable = s.get("player_character_ids")
    require(_unique_refs(playable, chars) and len(playable) == 2,
            "invalid_scenario", "two distinct playable character ids required")
    for char in chars.values():
        for key in ("name", "role", "persona_zh"):
            require(isinstance(char.get(key), str), "invalid_scenario", f"character.{key}")
        require(isinstance(char.get("tags", []), list) and all(isinstance(x, str) for x in char.get("tags", [])),
                "invalid_scenario", "character.tags")
        location = identifier(char.get("location"), "character.location")
        require(location in loc_ids, "invalid_scenario", "unknown character location")
        base = char.get("base_traits")
        require(isinstance(base, dict) and set(base) == set(traits), "invalid_scenario", "trait key set mismatch")
        for k, v in base.items():
            number(v, f"base_traits.{k}", 0, 1)
        if "traits" in char:
            current_traits = char["traits"]
            require(isinstance(current_traits, dict) and current_traits == base,
                    "invalid_scenario", "initial traits must equal base_traits")
            for k, v in current_traits.items():
                number(v, f"traits.{k}", 0, 1)
    main = s.get("main", {})
    require(isinstance(main, dict), "invalid_scenario", "main: object required")
    nodes = _unique(main.get("nodes"), "node_id", "main.nodes")
    current = identifier(main.get("start_node_id"), "main.start_node_id")
    require(current in nodes, "invalid_scenario", "unknown start node")
    visited, participants = set(), set()
    while current is not None:
        require(current in nodes and current not in visited, "invalid_scenario", "unknown/cyclic main node")
        visited.add(current)
        node = nodes[current]
        refs = node.get("required_players")
        require(_unique_refs(refs, playable) and bool(refs),
                "invalid_scenario", "required_players uses playable char ids")
        participants.update(refs)
        require(isinstance(node.get("prompt"), str), "invalid_scenario", "node.prompt")
        opts = node.get("options_by_player")
        require(isinstance(opts, dict) and set(opts) == set(refs), "invalid_scenario", "options_by_player uses required char ids")
        for char_id in refs:
            options = _unique(opts[char_id], "option_id", "options")
            require(bool(options), "invalid_scenario", "empty choices")
            for option in options.values():
                require(isinstance(option.get("label"), str), "invalid_scenario", "option.label")
                delta = option.get("trait_delta")
                require(isinstance(delta, dict) and set(delta) <= traits.keys(), "invalid_scenario", "unknown trait delta")
                for k, v in delta.items():
                    number(v, f"trait_delta.{k}", -1, 1)
        require("next_node_id" in node, "invalid_scenario", "next_node_id required (null for terminal)")
        current = node["next_node_id"]
        if current is not None:
            identifier(current, "main.next_node_id")
    require(visited == nodes.keys() and participants == set(playable), "invalid_scenario", "unreachable nodes or player never participates")
    main_memory_refs = set()
    # Optional mainline narrative observations. These preserve what was presented,
    # never certify the truth of quoted announcements, rumors or private messages.
    main_claim_ids = set()

    def validate_memories(entries: list, node_id: str | None = None) -> None:
        require(isinstance(entries, list), "invalid_scenario", "main observations must be a list")
        observation_keys = set()
        for entry in entries:
            require(isinstance(entry, dict), "invalid_scenario", "main observation must be an object")
            key = identifier(entry.get("observation_key"), "observation_key")
            require(key not in observation_keys, "invalid_scenario", "duplicate observation_key at node")
            observation_keys.add(key)
            holders = entry.get("holders")
            require(isinstance(holders, list) and bool(holders) and all(isinstance(x, str) for x in holders)
                    and len(set(holders)) == len(holders) and set(holders) <= chars.keys(),
                    "invalid_scenario", "main observation holders")
            require(isinstance(entry.get("text"), str) and 0 < len(entry["text"]) <= 10000,
                    "invalid_scenario", "main observation text")
            for claim_id, item in _unique(entry.get("belief_claims", []), "claim_id", "belief_claims").items():
                require(claim_id not in main_claim_ids and set(item) <= {"claim_id", "claim", "confidence"},
                        "invalid_scenario", "duplicate main claim id or unknown belief_claims field")
                main_claim_ids.add(claim_id)
                raw_claim = item.get("claim")
                Claim.model_validate(raw_claim)
                require(raw_claim.get("place") is None or raw_claim["place"] in loc_ids,
                        "invalid_scenario", "unknown main claim place")
                number(item.get("confidence", .8), "main claim confidence", 0, 1)
            main_memory_refs.update((holder, node_id, key) for holder in holders)
    validate_memories(main.get("opening_observations", []))
    for node in nodes.values():
        validate_memories(node.get("observations", []), node["node_id"])
    for trait in traits.values():
        for key in ("low", "high"):
            if key in trait:
                require(isinstance(trait[key], str), "invalid_scenario", f"trait.{key}")
    branch = s.get("branch", {})
    require(isinstance(branch, dict), "invalid_scenario", "branch: object required")
    mentioned = branch.get("mentioned_actors", [])
    require(isinstance(mentioned, list), "invalid_scenario", "mentioned_actors must be a list")
    for actor in mentioned:
        identifier(actor, "mentioned actor")
    require(len(mentioned) == len(set(mentioned)) and not set(mentioned) & chars.keys(),
            "invalid_scenario", "mentioned_actors must be distinct and outside the playable cast")
    fact_actors = chars.keys() | set(mentioned)
    facts = _unique(branch.get("facts"), "fact_id", "facts")
    require(not main_claim_ids.intersection(facts), "invalid_scenario", "main claim id overlaps a branch fact")
    for fact in facts.values():
        integer(fact.get("tick"), "fact.tick")
        claim = Claim.model_validate(fact.get("claim")).to_dict()
        require(claim["actor"] in fact_actors and (claim["place"] is None or claim["place"] in loc_ids),
                "invalid_scenario", "invalid fact character/location")
        fact["claim"] = claim

    def validate_observation(obs: dict, evidence: bool = False) -> None:
        require(isinstance(obs, dict), "invalid_scenario", "observation must be an object")
        fact_id = identifier(obs.get("fact_id"), "observation.fact_id")
        holder = identifier(obs.get("holder"), "observation.holder")
        require(fact_id in facts and holder in chars, "invalid_scenario", "observation references")
        slots = obs.get("slots")
        require(_unique_refs(slots, claim_slots) and {"actor", "act", "object"} <= set(slots),
                "invalid_scenario", "observation slots")
        require(not (set(slots) & set(EXPRESSION_SLOTS)), "invalid_scenario", "expression metadata is generated during transfer")
        if "origin_id" in obs:
            identifier(obs["origin_id"], "observation.origin_id")
        if "main_observation" in obs:
            ref = obs["main_observation"]
            require(not evidence and isinstance(ref, dict) and set(ref) == {"node_id", "observation_key"},
                    "invalid_scenario", "main_observation source")
            node_id = identifier(ref["node_id"], "main_observation.node_id")
            key = identifier(ref["observation_key"], "main_observation.observation_key")
            require((holder, node_id, key) in main_memory_refs, "invalid_scenario", "main observation holder/reference")
        number(obs.get("confidence", .8), "observation.confidence", 0, 1)
        require(obs.get("certainty", "seen") in ("seen", "heard", "guess"), "invalid_scenario", "observation certainty")
        if evidence or obs.get("evidence_id") is not None:
            identifier(obs.get("evidence_id"), "evidence_id")
        if evidence:
            place = identifier(obs.get("place"), "evidence.place")
            require(place in loc_ids, "invalid_scenario", "evidence.place")
            integer(obs.get("available_tick", 0), "available_tick")
            require(isinstance(obs.get("description"), str), "invalid_scenario", "evidence.description required")
            require(type(obs.get("known", False)) is bool, "invalid_scenario", "evidence.known")

    require(isinstance(branch.get("observations"), list), "invalid_scenario", "observations required")
    for obs in branch["observations"]:
        validate_observation(obs)
    evs = _unique(branch.get("evidence", []), "evidence_id", "evidence")
    for obs in evs.values():
        validate_observation(obs, True)
    supported = {"wait", "share", "verify", "move", "act", "finish"}
    def validate_weights(weights: dict) -> None:
        require(isinstance(weights, dict) and set(weights) <= traits.keys(),
                "invalid_scenario", "decision preference trait keys")
        for weight in weights.values():
            number(weight, "decision preference weight", -1, 1)

    preferences = branch.get("decision_preferences")
    if "decision_preferences" in branch:
        require(isinstance(preferences, dict) and set(preferences) <= supported,
                "invalid_scenario", "decision_preferences action types")
        for weights in preferences.values():
            validate_weights(weights)
    types = branch.get("allowed_action_types")
    require(_unique_refs(types, supported) and "wait" in types,
            "invalid_scenario", "supported action types; wait is required")
    integer(branch.get("max_decisions"), "max_decisions", 1)
    end = branch.get("end_condition")
    require(end is None or (isinstance(end, dict) and end.get("type") in ("all_informed", "action_count")),
            "invalid_scenario", "unsupported end_condition")
    if end:
        if end["type"] == "all_informed":
            fact_id = identifier(end.get("fact_id"), "end_condition.fact_id")
            require(fact_id in facts, "invalid_scenario", "end fact")
        else:
            require(end.get("action_type") in types, "invalid_scenario", "end action type")
            integer(end.get("count"), "end count", 1)
    actions = _unique(branch.get("actions", []), "option_id", "branch.actions")
    for action in actions.values():
        require(action["option_id"] != "wait" and not action["option_id"].startswith(("share:", "verify:", "move:")),
                "invalid_scenario", "configured option_id collides with reserved generated ids")
        require(action.get("type") in ("act", "finish") and action["type"] in types,
                "invalid_scenario", "configured actions must be act/finish")
        require(isinstance(action.get("description"), str), "invalid_scenario", "action.description")
        if action.get("actor") is not None:
            actor = identifier(action["actor"], "action.actor")
            require(actor in chars, "invalid_scenario", "unknown action.actor")
        if action.get("target") is not None:
            identifier(action["target"], "action.target")
        if action.get("place") is not None:
            place = identifier(action["place"], "action.place")
            require(place in loc_ids, "invalid_scenario", "unknown action.place")
        effect = action.get("effect", {})
        require(isinstance(effect, dict), "invalid_scenario", "action.effect")
        if effect:
            identifier(effect.get("resource"), "effect.resource")
            number(effect.get("delta"), "effect.delta", -1e12, 1e12)
        guard = action.get("requires_belief")
        require(guard is None or isinstance(guard, dict), "invalid_scenario", "requires_belief must be an object")
        if guard is not None:
            slot = identifier(guard.get("slot"), "requires_belief.slot")
            require(slot in claim_slots and "equals" in guard, "invalid_scenario", "requires_belief guard")
            _validate_claim_value(slot, guard["equals"])
        if "conditions" in action:
            _validate_action_conditions(action, chars, evs, claim_slots)
    candidate_preferences = branch.get("candidate_preferences", [])
    require(isinstance(candidate_preferences, list), "invalid_scenario", "candidate_preferences must be a list")
    selectors = set()
    for preference in candidate_preferences:
        require(isinstance(preference, dict) and set(preference) in (
            {"type", "option_id", "weights"}, {"type", "target", "weights"},
            {"type", "target", "source_claim", "weights"}),
            "invalid_scenario", "candidate preference requires exactly one selector")
        kind = identifier(preference["type"], "candidate preference type")
        require(kind in types, "invalid_scenario", "candidate preference type must be enabled")
        if "option_id" in preference:
            field = "option_id"
            option = identifier(preference[field], "candidate preference option")
            require((option == "wait" and kind == "wait") or
                    (option in actions and actions[option]["type"] == kind),
                    "invalid_scenario", "candidate preference option must be a configured action or wait")
        else:
            field = "target"
            option = identifier(preference[field], "candidate preference target")
            require((kind == "share" and option in chars) or
                    (kind in ("verify", "move") and option in evs),
                    "invalid_scenario", "candidate preference target must identify a listener or evidence")
        source_claim = preference.get("source_claim", {})
        if "source_claim" in preference:
            require(kind == "share" and isinstance(source_claim, dict) and source_claim
                    and set(source_claim) <= claim_slots,
                    "invalid_scenario", "candidate source_claim must be a nonempty share claim filter")
            for key, value in source_claim.items():
                _validate_claim_value(key, value)
        selector = (kind, field, option, tuple(sorted(source_claim.items())))
        require(selector not in selectors, "invalid_scenario", "duplicate candidate preference selector")
        selectors.add(selector)
        validate_weights(preference["weights"])
    require(isinstance(branch.get("resources", {}), dict), "invalid_scenario", "resources: object required")
    for key, value in branch.get("resources", {}).items():
        identifier(key, "resource")
        number(value, "resource value", -1e12, 1e12)
    for section in ("known_relations", "memory_transfer", "distortion_params", "dialog_templates"):
        require(isinstance(s.get(section, {}), dict), "invalid_scenario", f"{section}: object required")
    for char_id, relations in s.get("known_relations", {}).items():
        require(char_id in chars and isinstance(relations, dict), "invalid_scenario", "known relations")
        for target, trust in relations.items():
            require(target in chars, "invalid_scenario", "relation target")
            number(trust, "trust", 0, 1)
    transfer = s.get("memory_transfer", {})
    require(isinstance(transfer, dict) and set(transfer) <= {"own_choices", "own_observations"}
            and all(type(v) is bool for v in transfer.values()), "invalid_scenario", "memory_transfer")
    params = s.get("distortion_params", {})
    infer_values = params.get("infer_values", {})
    # Inferred strings become Claim values and must satisfy the same ID bounds.
    if isinstance(infer_values, dict):
        for slot in ("intent", "place"):
            choices = infer_values.get(slot)
            if isinstance(choices, list):
                for value in choices:
                    identifier(value, f"infer_values.{slot}")
    validate_params(params, set(traits), set(chars), loc_ids)
    if "quantified" in params:
        from .quantified import validate_quantified

        validate_quantified(params["quantified"], set(chars), loc_ids, facts)
    return s


def export_schemas(directory: str | Path) -> None:
    """Publish machine-readable boundary schemas without third-party packages."""
    from .schemas import SCHEMAS
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    for name, schema in SCHEMAS.items():
        (path / f"{name}.schema.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
