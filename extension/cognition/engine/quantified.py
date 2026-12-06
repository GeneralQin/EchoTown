"""Opt-in identity-based, two-stage distortion for configured fact profiles."""
from copy import deepcopy
from math import isclose, prod

from .models import DATE_EXACT, DATE_COARSE, _validate_claim_value, number, require
from .params import OPS

DEFAULT_OPS = {
    "omit": {"m": .20, "n": .80, "r": .25},
    "drop_hedge": {"m": 1., "n": 0., "r": .30},
    "infer": {"m": .60, "n": .40, "r": .20},
    "exaggerate": {"m": .40, "n": .60, "r": .25},
    "taint": {"m": .50, "n": .50, "r": .20},
}
DETAIL_SLOTS = {"place", "time", "intent"}
TONE_LEVELS = ("neutral", "negative", "strong_negative")
HEDGE_STEP = {"guess": "heard", "heard": "seen"}
UNCERTAINTY = {"seen": .15, "heard": .50, "guess": .85}


def validate_quantified(config, chars, places, facts):
    require(isinstance(config, dict) and set(config) <= {"default_identity", "identity", "profiles", "ops"},
            "invalid_scenario", "quantified distortion fields")
    number(config.get("default_identity", .60), "quantified.default_identity", 0, 1)
    identity = config.get("identity", {})
    require(isinstance(identity, dict) and set(identity) <= chars, "invalid_scenario", "quantified speakers")
    for speaker, targets in identity.items():
        require(isinstance(targets, dict) and set(targets) <= chars - {speaker},
                "invalid_scenario", "quantified listeners")
        for value in targets.values():
            number(value, "quantified.identity", 0, 1)
    weights = config.get("ops", {})
    require(isinstance(weights, dict) and set(weights) <= set(OPS), "invalid_scenario", "quantified operations")
    for op, spec in weights.items():
        require(isinstance(spec, dict) and set(spec) == {"m", "n", "r"}, "invalid_scenario", f"{op} requires m/n/r")
        m, n, _ = (number(spec[key], f"{op}.{key}", 0, 1) for key in ("m", "n", "r"))
        require(isclose(m + n, 1., abs_tol=1e-12), "invalid_scenario", f"{op}: m + n must equal 1")
    profiles = config.get("profiles", {})
    require(isinstance(profiles, dict) and set(profiles) <= facts.keys(),
            "invalid_scenario", "quantified profiles must reference branch facts")
    for profile in profiles.values():
        require(isinstance(profile, dict) and set(profile) <= {"details", "infer_values"},
                "invalid_scenario", "quantified profile fields")
        details = profile.get("details", [])
        require(isinstance(details, list) and all(isinstance(slot, str) and slot in DETAIL_SLOTS for slot in details)
                and len(details) == len(set(details)), "invalid_scenario", "quantified detail slots")
        values = profile.get("infer_values", {})
        require(isinstance(values, dict) and set(values) <= set(details),
                "invalid_scenario", "quantified inference slots must be declared details")
        for slot, choices in values.items():
            require(isinstance(choices, list) and bool(choices), "invalid_scenario", "quantified inference candidates")
            for choice in choices:
                require(choice not in (None, "unknown"), "invalid_scenario", "inference must assert a value")
                _validate_claim_value(slot, choice)
                if slot == "place":
                    require(choice in places, "invalid_scenario", "unknown inference place")
            require(len(choices) == len(set(choices)), "invalid_scenario", "duplicate inference candidates")


def coarse_date(value):
    if not isinstance(value, str) or (match := DATE_EXACT.fullmatch(value)) is None:
        return None
    anchor, offset = match.groups()
    day = int(offset)
    if day == 0:
        return None
    direction = "after" if day > 0 else "before"
    return f"{direction}:{anchor}"


def _detail_score(value):
    if value in (None, "unknown"):
        return 0.
    if isinstance(value, str) and DATE_COARSE.fullmatch(value):
        return .5
    return 1.


def distort_quantified(belief, config, profile, speaker, listener, rng, *,
                      type_weights=None, speaker_traits=None, trait_weights=None):
    """Apply the authored profile using only the speaker's current claim."""
    claim = deepcopy(belief["claim"])
    details = sorted(profile.get("details", []))
    candidates = profile.get("infer_values", {})
    gaps = sorted(slot for slot in candidates if claim[slot] in (None, "unknown"))
    q = belief["confidence"]
    inputs = {
        "A": config.get("identity", {}).get(speaker, {}).get(listener, config.get("default_identity", .60)),
        "B": UNCERTAINTY[claim["certainty"]],
        "C": sum(_detail_score(claim[slot]) for slot in details) / len(details) if details else 0.,
        "G": len(gaps) / len(candidates) if candidates else 0.,
        "q": q,
        "x": .20 + .80 * (1 - q),
    }
    # The legacy A and C above are relationship/detail factors. Personality is separate.
    multiplier = 1.
    if speaker_traits is not None or trait_weights is not None:
        require(isinstance(speaker_traits, dict) and isinstance(trait_weights, dict)
                and set(trait_weights) <= speaker_traits.keys(), "invalid_scenario", "relay personality")
        contributions = {
            key: (number(speaker_traits[key], key, 0, 1) - .5) * number(weight, key, -1, 1)
            for key, weight in trait_weights.items()
        }
        multiplier = max(0., 1. + sum(contributions.values()))
        inputs["personality"] = {
            "trait_values": dict(speaker_traits), "trait_weights": dict(trait_weights),
            "contributions": contributions, "multiplier": multiplier,
        }

    def operation_chance(op, spec):
        information_key = "G" if op == "infer" else "C"
        information = spec["m"] * inputs["B"] + spec["n"] * inputs[information_key]
        return min(1., multiplier * inputs["x"] * inputs["A"] * information)

    selected = None
    distribution = {}
    if type_weights is not None:
        base = {
            op: operation_chance(op, config.get("ops", {}).get(op, DEFAULT_OPS[op]))
            for op in OPS if _eligible(op, claim, details, gaps)
        }
        weights = {op: chance * type_weights[op] for op, chance in base.items() if chance > 0}
        total = sum(weights.values())
        # Keep the probability of an unchanged relay, then split the remaining mass by type.
        preserve = prod(1 - chance for chance in base.values()) if total else 1.
        distribution = {op: (1 - preserve) * weight / total for op, weight in weights.items()}
        distribution["preserve"] = preserve
        draw = rng.random()
        cutoff = 0.
        for candidate, probability in distribution.items():
            cutoff += probability
            if draw < cutoff:
                selected = candidate
                break
        inputs["type_draw"] = {
            "selected": selected or "preserve", "roll": draw, "probabilities": distribution,
            "draw_kind": "cumulative_probability", "candidates": list(distribution),
            "base_chances": base, "type_weights": dict(type_weights),
        }

    operations, diff = [], []
    for op in OPS:
        spec = config.get("ops", {}).get(op, DEFAULT_OPS[op])
        information_key = "G" if op == "infer" else "C"
        factors = [
            {"name": key, "value": inputs[key], "weight": weight, "contribution": inputs[key] * weight}
            for key, weight in (("A", 1.), ("x", 1.), ("B", spec["m"]), (information_key, spec["n"]))
        ]
        chance = operation_chance(op, spec) if type_weights is None else distribution.get(op, 0.)
        eligible = _eligible(op, claim, details, gaps)
        roll = rng.random() if eligible and type_weights is None else None
        record = {"op": op, "p": chance if eligible else 0., "roll": roll, "applied": False,
                  "applicable": bool(eligible), "level": "preserved" if eligible else "not_applicable",
                  "slot": None, "before": None, "after": None, "factors": factors,
                  "severity_p": spec["r"], "severity_roll": None}
        operations.append(record)
        if type_weights is None and (roll is None or roll >= chance):
            continue
        if type_weights is not None and op != selected:
            continue

        slot = rng.choice(eligible) if len(eligible) > 1 else eligible[0]
        value = None
        if op == "infer":
            choices = sorted(candidates[slot])
            value = rng.choice(choices) if len(choices) > 1 else choices[0]
        partial, complete = _outcomes(op, claim, slot, value)
        severity_roll = rng.random() if partial is not None and partial != complete else None
        is_complete = severity_roll is None or severity_roll < spec["r"]
        after, expression = complete if is_complete else partial
        before = claim[slot]
        record.update(applied=True, slot=slot, before=before, after=after,
                      level="complete" if is_complete else "partial", severity_roll=severity_roll)
        claim[slot] = after
        diff.append({"slot": slot, "before": before, "after": after, "op": op, "p": chance})
        if op == "infer":
            expression_slot = f"{slot}_expression"
            claim[expression_slot] = expression
            diff.append({"slot": expression_slot, "before": None, "after": expression, "op": op, "p": chance})
        elif op == "omit" and after is None:
            expression_slot = f"{slot}_expression"
            if expression_slot in claim:
                old_expression = claim.pop(expression_slot)
                diff.append({"slot": expression_slot, "before": old_expression, "after": None, "op": op, "p": chance})
    return claim, operations, diff, inputs


def _eligible(op, claim, details, gaps):
    if op == "omit":
        return [slot for slot in details if _detail_score(claim[slot])]
    if op == "infer":
        return gaps
    if op == "drop_hedge":
        return ["certainty"] if claim["certainty"] in HEDGE_STEP else []
    if op == "exaggerate":
        return ["intensity"] if claim["intensity"] < 2 else []
    return ["tone"] if claim["tone"] != TONE_LEVELS[-1] else []


def _outcomes(op, claim, slot, value):
    if op == "omit":
        coarse = coarse_date(claim[slot]) if slot == "time" else None
        return (coarse, None) if coarse is not None else None, (None, None)
    if op == "infer":
        return (value, "tentative"), (value, "asserted")
    if op == "drop_hedge":
        return (HEDGE_STEP[claim[slot]], None), ("seen", None)
    if op == "exaggerate":
        return (claim[slot] + 1, None), (2, None)
    return (TONE_LEVELS[TONE_LEVELS.index(claim[slot]) + 1], None), (TONE_LEVELS[-1], None)

