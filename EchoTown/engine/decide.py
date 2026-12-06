from .models import DecisionProposal, require
from .templates import rule_explanation


def validate_proposal(context: dict, raw: dict) -> dict:
    proposal = DecisionProposal.model_validate(raw).to_dict()
    choices = {a["option_id"]: a for a in context["allowed_actions"]}
    require(proposal["selected_option_id"] in choices, "invalid_option", "candidate not in this context")
    known = {b["belief_id"] for b in context["beliefs"]}
    require(set(proposal["basis"]) <= known, "invalid_evidence", "basis not owned by actor")
    required = choices[proposal["selected_option_id"]].get("required_belief_ids", [])
    require(set(required) <= set(proposal["basis"]), "invalid_evidence", "basis missing action requirements")
    require(set(proposal["trait_keys"]) <= context["character"]["traits"].keys(),
            "invalid_trait", "unknown trait key")
    about_ids = known | set(context["known_relations"]) | {context["character"]["char_id"]}
    for belief in context["beliefs"]:
        about_ids.update((belief["claim"]["actor"], belief["claim"]["object"]))
    for action in context["allowed_actions"]:
        if action["target"]:
            about_ids.add(action["target"])
    for judgment in proposal["judgments"]:
        require(set(judgment["basis"]) <= known, "invalid_evidence", "judgment basis not owned")
        require(judgment["about"] in about_ids, "invalid_target", "unknown judgment target")
    return proposal


def rule_scores(context: dict) -> list[dict]:
    """Score the legal actions using only the prepared character context."""
    traits = context["character"]["traits"]
    preferences = context.get("decision_preferences")
    explicit_preferences = preferences is not None or any(
        "trait_weights" in action for action in context["allowed_actions"])
    trait_mean = sum(traits[key] for key in sorted(traits)) / len(traits)
    beliefs = {b["belief_id"]: b for b in context["beliefs"]}
    relations = context["known_relations"]
    experiences = context["recent_experiences"]
    completed_options = {entry.get("option_id") for entry in experiences
                         if entry["kind"] == "action" and entry.get("type") == "act"}
    received_messages = [entry for entry in experiences if entry["kind"] == "message"]

    def factors(action: dict) -> dict:
        kind = action["type"]
        basis = action.get("required_belief_ids") or (
            [action["source_belief"]] if action["source_belief"] else [])
        confidence = min((beliefs[bid]["confidence"] for bid in basis), default=0.0)
        target = action["target"]
        if kind == "verify":
            parts = {"base": 1.05}
            if not explicit_preferences:
                parts["trait_mean"] = trait_mean * 0.3
        elif kind == "share":
            belief = beliefs.get(action["source_belief"])
            if belief is None:
                return {"missing_belief": 0.0}
            unchanged_from_target = (belief["source_char"] == target
                                     and belief["updated_tick"] == belief["created_tick"])
            if unchanged_from_target or any(message["from"] == target and message["claim"] == belief["claim"]
                                            for message in received_messages):
                return {"echo": 0.0}
            trust = relations.get(target, 0.5)
            parts = {"base": 0.3, "confidence": confidence * 0.5, "trust": trust * 0.3}
            if not explicit_preferences:
                parts["trait_mean"] = (1 - trait_mean) * 0.2
        elif kind == "act":
            if action["option_id"] in completed_options:
                return {"recently_completed": 0.0}
            parts = {"base": 0.8, "confidence": confidence * 0.4}
        elif kind == "finish":
            parts = {"base": 0.55}
        elif kind == "move":
            if target is None:
                return {"no_known_goal": 0.0}
            parts = {"base": 0.67}
            if not explicit_preferences:
                parts["trait_mean"] = trait_mean * 0.2
        else:
            parts = {"base": 0.5}
        if explicit_preferences:
            weights = action.get("trait_weights", (preferences or {}).get(kind, {}))
            for key, weight in sorted(weights.items()):
                if weight:
                    parts[f"trait:{key}"] = (traits[key] - 0.5) * weight
        return parts

    scores = []
    for action in context["allowed_actions"]:
        parts = factors(action)
        score = 0.0
        for contribution in parts.values():
            score += contribution
        scores.append({"option_id": action["option_id"], "score": score, "factors": parts})
    return scores


def rule_decide(context: dict) -> dict:
    scores = rule_scores(context)
    require(bool(scores), "no_action", "at least one safe candidate required")
    best = max(scores, key=lambda item: item["score"])
    selected = next(action for action in context["allowed_actions"] if action["option_id"] == best["option_id"])
    basis = selected.get("required_belief_ids") or (
        [selected["source_belief"]] if selected["source_belief"] else [])
    judgments = []
    if basis and "required_belief_ids" not in selected:
        belief = next(belief for belief in context["beliefs"] if belief["belief_id"] == basis[0])
        judgments = [{"about": belief["claim"]["actor"],
                      "stance": "suspect" if belief["claim"]["tone"] == "negative" else "neutral",
                      "score": belief["confidence"], "basis": basis[:]}]
    explicit_preferences = "decision_preferences" in context or any(
        "trait_weights" in action for action in context["allowed_actions"])
    trait_keys = (sorted(context["character"]["traits"]) if not explicit_preferences
                  else [key.removeprefix("trait:") for key in best["factors"] if key.startswith("trait:")])
    return {"selected_option_id": selected["option_id"], "judgments": judgments,
            "basis": basis[:], "trait_keys": trait_keys, "explanation": rule_explanation(selected)}
