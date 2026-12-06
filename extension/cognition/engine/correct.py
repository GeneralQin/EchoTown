from copy import deepcopy

from .belief import BeliefSupport, combined_confidence
from .models import EXPRESSION_SLOTS
from .quantified import coarse_date


def _copy_expression(claim, incoming_claim, slot):
    key = f"{slot}_expression"
    if key in EXPRESSION_SLOTS:
        if key in incoming_claim:
            claim[key] = incoming_claim[key]
        else:
            claim.pop(key, None)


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
        if slot == "time" and not direct and old_value is not None and old_value != new_value:
            if coarse_date(old_value) == new_value:
                # A vague retelling neither displaces nor corroborates an exact date.
                continue
            if coarse_date(new_value) == old_value and slot not in held.local_slots:
                claim[slot], slots[slot] = new_value, sources
                _copy_expression(claim, new["claim"], slot)
                continue
        if direct and (slot not in held.local_slots or any(origin[0] == "document" for origin in sources)):
            # Replace a relayed version of this witness's own testimony.
            previous = {origin: weight for origin, weight in previous.items() if origin not in sources}
            other_versions = {value: {origin: weight for origin, weight in support.items() if origin not in sources}
                              for value, support in other_versions.items()}
            fresh = sources
        else:
            fresh = {origin: weight for origin, weight in sources.items() if origin not in recorded}
        if slot not in slots or old_value == new_value:
            claim[slot], slots[slot] = new_value, previous | fresh
            if direct or slot not in held.slots:
                _copy_expression(claim, new["claim"], slot)
        else:
            competing = other_versions.get(new_value, {}) | fresh
            if direct or (slot not in held.local_slots
                          and combined_confidence(competing) > combined_confidence(previous)):
                claim[slot], slots[slot] = new_value, competing
                _copy_expression(claim, new["claim"], slot)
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

