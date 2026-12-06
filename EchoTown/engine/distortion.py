from copy import deepcopy
from .params import OPS, probability


def distort(belief: dict, traits: dict, params: dict, rng) -> tuple[dict, list, list]:
    """Read only the speaker's version. Full facts are intentionally not an input."""
    claim = deepcopy(belief["claim"])
    operations, diff = [], []
    for op in OPS:
        p, factors = probability(op, params, traits, belief)
        roll = rng.random()
        slot = None
        after = None
        if op == "omit":
            eligible = [k for k in ("place", "time", "intent") if claim.get(k) is not None
                        and (k != "intent" or claim[k] != "unknown")]
            if eligible:
                slot = rng.choice(eligible)
        elif op == "drop_hedge" and claim["certainty"] != "seen":
            slot = "certainty"
            after = {"guess": "heard", "heard": "seen"}[claim[slot]]
        elif op == "infer":
            values = params.get("infer_values", {})
            eligible = [k for k in sorted(values) if claim.get(k) in (None, "unknown")]
            if eligible:
                slot = rng.choice(eligible)
                after = rng.choice(values[slot])
                if slot == "intent" and after == "unknown":
                    after = claim.get(slot)
        elif op == "exaggerate" and claim["intensity"] < 2:
            slot, after = "intensity", claim["intensity"] + 1
        elif op == "taint" and claim["tone"] != "negative":
            slot, after = "tone", "negative"
        before = deepcopy(claim.get(slot)) if slot else None
        applied = bool(slot and roll < p and before != after)
        if applied:
            claim[slot] = after
            diff.append({"slot": slot, "before": before, "after": after, "op": op, "p": p})
        operations.append({"op": op, "p": p, "roll": roll, "applied": applied,
                           "slot": slot, "before": before,
                           "after": deepcopy(after if applied else before), "factors": factors})
    return claim, operations, diff
