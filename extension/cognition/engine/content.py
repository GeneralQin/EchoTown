"""Compose approved mainline content with an independently supplied branch."""
from copy import deepcopy
from .models import validate_scenario


def compose_scenario(mainline: dict, branch: dict, *, scenario_id: str,
                     distortion_params: dict | None = None) -> dict:
    """No hidden branch truth is inferred from narrative quotations."""
    scenario = {"scenario_id": scenario_id, "title": mainline["title"], "required_players": 2,
                "trait_schema": deepcopy(mainline["trait_schema"]),
                "characters": deepcopy(mainline["characters"]),
                "player_character_ids": deepcopy(mainline["player_character_ids"]),
                "locations": deepcopy(mainline["locations"]), "main": deepcopy(mainline["main"]),
                "branch": deepcopy(branch), "memory_transfer": deepcopy(mainline["memory_transfer"]),
                "distortion_params": deepcopy(distortion_params or {}), "dialog_templates": {}}
    return validate_scenario(scenario)
