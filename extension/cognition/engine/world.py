from copy import deepcopy
from .models import Character


class World:
    def __init__(self, scenario: dict):
        self.facts = {x["fact_id"]: deepcopy(x) for x in scenario["branch"]["facts"]}
        self.characters = {}
        for raw in scenario["characters"]:
            char = Character(raw["char_id"], raw["name"], raw["role"], raw["persona_zh"],
                             deepcopy(raw.get("tags", [])), deepcopy(raw["base_traits"]),
                             deepcopy(raw["base_traits"]), None, None, "ai", raw["location"])
            self.characters[char.char_id] = char.to_dict()
        self.resources = deepcopy(scenario["branch"].get("resources", {}))


def local_claim(fact: dict, slots: list[str], certainty: str = "seen") -> dict:
    """Create an observation with explicit gaps; never backfill unseen fields."""
    defaults = {"place": None, "time": None, "intent": None,
                "certainty": certainty, "intensity": 0, "tone": "neutral"}
    claim = {**defaults, **{key: deepcopy(fact["claim"][key]) for key in slots}}
    claim["certainty"] = certainty
    return claim
