from copy import deepcopy
from .models import require, identifier, integer

SUBMISSION_KEYS = {"run_id", "request_id", "player_id", "node_id", "option_id", "expected_revision"}


def validate_submission(value: dict) -> dict:
    require(isinstance(value, dict) and set(value) == SUBMISSION_KEYS,
            "invalid_choice", "ChoiceSubmission fields must match contract")
    for key in SUBMISSION_KEYS - {"expected_revision"}:
        identifier(value[key], key)
    integer(value["expected_revision"], "expected_revision")
    return deepcopy(value)


def apply_delta(traits: dict, delta: dict) -> dict:
    after = deepcopy(traits)
    for key, change in delta.items():
        after[key] = max(0., min(1., traits[key] + change))
    return after
