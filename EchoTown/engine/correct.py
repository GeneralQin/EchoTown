from copy import deepcopy

from .belief import BeliefSupport, combined_confidence


def correction_record(corr_id: str, old: dict, new: dict, evidence: dict, tick: int) -> dict:
    return {"corr_id": corr_id, "holder": old["holder"], "belief_id": old["belief_id"],
            "before": {"claim": deepcopy(old["claim"]), "confidence": old["confidence"]},
            "after": {"claim": deepcopy(new["claim"]), "confidence": new["confidence"]},
            "evidence": deepcopy(evidence), "tick": tick}


def reconcile_belief(old: dict, new: dict, held: BeliefSupport,
                     incoming: BeliefSupport) -> tuple[dict, BeliefSupport, bool]:
    claim = old["claim"].copy()
    slots = held.slots.copy()
    local_slots = held.local_slots | incoming.local_slots
    alternatives = held.alternatives.copy()
    conflict = False
    for slot, sources in incoming.slots.items():
        old_value, new_value = claim[slot], new["claim"][slot]
        previous = slots.get(slot, {})
        other_versions = alternatives.get(slot, {}).copy()
        recorded = set(previous)
        for support in other_versions.values():
            recorded.update(support)
        direct = slot in incoming.local_slots
        if direct and slot not in held.local_slots:
            # Replace a relayed version of this witness's own testimony.
            previous = {origin: weight for origin, weight in previous.items() if origin not in sources}
            other_versions = {value: {origin: weight for origin, weight in support.items() if origin not in sources}
                              for value, support in other_versions.items()}
            fresh = sources
        else:
            fresh = {origin: weight for origin, weight in sources.items() if origin not in recorded}
        if slot not in slots or old_value == new_value:
            claim[slot], slots[slot] = new_value, previous | fresh
        else:
            competing = other_versions.get(new_value, {}) | fresh
            if direct or (slot not in held.local_slots
                          and combined_confidence(competing) > combined_confidence(previous)):
                claim[slot], slots[slot] = new_value, competing
                other_versions[old_value] = previous
                other_versions.pop(new_value, None)
            else:
                other_versions[new_value] = competing
                conflict = True
        alternatives[slot] = {value: support for value, support in other_versions.items() if support}

    # Wording from the new source describes its version. Preserve the old
    # wording when the resulting claim includes assertions it did not supply.
    if all(slot in incoming.slots and claim[slot] == new["claim"][slot] for slot in slots):
        if claim != old["claim"] or incoming.local_slots - held.local_slots:
            claim["certainty"] = new["claim"]["certainty"]
    return claim, BeliefSupport(slots, local_slots, alternatives), conflict
