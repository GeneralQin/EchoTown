from copy import deepcopy
from dataclasses import dataclass, field
from math import prod

from .models import Belief, EXPRESSION_SLOTS

ObservationOrigin = tuple[str, str]
SourceConfidence = dict[ObservationOrigin, float]


def combined_confidence(sources: SourceConfidence) -> float:
    if len(sources) == 1:
        return next(iter(sources.values()))
    return 1. - prod(1. - confidence for confidence in sources.values())


@dataclass
class BeliefSupport:
    # Observation origin and confidence for each asserted slot. Placeholder
    # values in a partial Claim never receive support.
    slots: dict[str, SourceConfidence]
    local_slots: frozenset[str] = frozenset()
    alternatives: dict[str, dict[str | int, SourceConfidence]] = field(default_factory=dict)

    @classmethod
    def observed(cls, claim: dict, visible: list[str], origin: ObservationOrigin,
                 confidence: float) -> "BeliefSupport":
        slots = {slot: {origin: confidence} for slot in visible
                 if slot != "certainty" and claim[slot] is not None
                 and (slot != "intent" or claim[slot] != "unknown")}
        return cls(slots, frozenset(slots))

    def transmitted(self, diff: list[dict], trust: float) -> "BeliefSupport":
        slots = self.slots.copy()
        for change in diff:
            slot = change["slot"]
            if slot == "certainty" or slot in EXPRESSION_SLOTS:
                continue
            if change["after"] is None or (slot == "intent" and change["after"] == "unknown"):
                slots.pop(slot, None)
                continue
            sources = slots.get(slot) or self.slots.get(slot) or self.slots["actor"]
            # One retelling can introduce an assertion, even after several
            # witnesses agreed on the original version.
            origin = max(sources, key=lambda key: (sources[key], key))
            slots[slot] = {origin: sources[origin]}
        return BeliefSupport({slot: {origin: confidence * trust for origin, confidence in sources.items()}
                              for slot, sources in slots.items()})

    def confidence(self) -> float:
        return min(combined_confidence(sources) for sources in self.slots.values())

    def signature(self) -> tuple:
        return tuple((slot, tuple(sorted(sources.items()))) for slot, sources in sorted(self.slots.items()))


def make_belief(belief_id: str, holder: str, claim: dict, tick: int, *,
                kind: str = "observed", source_msg=None, source_char=None,
                depth: int = 0, confidence: float = .8, trust: float = 1.) -> dict:
    return Belief(belief_id, holder, deepcopy(claim), kind, source_msg, source_char,
                  depth, confidence, trust, "active", tick, tick).to_dict()


def active_beliefs(beliefs: dict, holder: str) -> list[dict]:
    return [b for b in beliefs.values() if b["holder"] == holder and b["status"] == "active"]
