"""Configurable distortion probabilities; no hard-coded personality keys."""
from .models import number, require

OPS = ("omit", "drop_hedge", "infer", "exaggerate", "taint")


def validate_params(params: dict, trait_keys: set, chars: set, places: set) -> None:
    require(isinstance(params, dict) and not set(params) - {"ops", "infer_values", "quantified"},
            "invalid_scenario", "distortion_params fields")
    ops = params.get("ops", {})
    require(isinstance(ops, dict) and set(ops) <= set(OPS), "invalid_scenario", "distortion operation")
    for op, cfg in ops.items():
        require(isinstance(cfg, dict) and not set(cfg) - {"base", "trait_weights", "trust_weight", "depth_weight", "gap_weight"},
                "invalid_scenario", f"{op} config fields")
        number(cfg.get("base", 0), f"{op}.base", 0, 1)
        weights = cfg.get("trait_weights", {})
        require(isinstance(weights, dict) and set(weights) <= trait_keys, "invalid_scenario", "distortion trait keys")
        for value in weights.values():
            number(value, "trait weight", -1, 1)
        for key in ("trust_weight", "depth_weight", "gap_weight"):
            number(cfg.get(key, 0), key, -1, 1)
    values = params.get("infer_values", {})
    require(isinstance(values, dict) and set(values) <= {"intent", "place", "time"}, "invalid_scenario", "infer slots")
    for slot, choices in values.items():
        require(isinstance(choices, list) and bool(choices), "invalid_scenario", "inference values")
        for value in choices:
            if slot == "time":
                require(type(value) is int and value >= 0, "invalid_scenario", "inference time")
            elif slot == "place":
                require(isinstance(value, str) and value in places, "invalid_scenario", "inference place")
            else:
                require(isinstance(value, str) and bool(value), "invalid_scenario", "inference intent")


def probability(op: str, cfg: dict, traits: dict, belief: dict) -> tuple[float, list]:
    spec = cfg.get("ops", {}).get(op, {})
    factors = [{"name": "base", "value": spec.get("base", 0), "weight": 1,
                "contribution": spec.get("base", 0)}]
    p = float(spec.get("base", 0))
    inputs = [(f"trait:{key}", traits[key], weight) for key, weight in sorted(spec.get("trait_weights", {}).items())]
    inputs += [
        ("source_distrust", 1 - belief["trust_in_source"], spec.get("trust_weight", 0)),
        ("depth_scaled", min(belief["depth"] / 5, 1), spec.get("depth_weight", 0)),
        ("information_gap", sum(belief["claim"].get(k) in (None, "unknown")
                                for k in ("place", "time", "intent")) / 3, spec.get("gap_weight", 0)),
    ]
    for name, value, weight in inputs:
        if weight:
            contribution = value * weight
            p += contribution
            factors.append({"name": name, "value": value, "weight": weight, "contribution": contribution})
    return max(0., min(1., p)), factors
