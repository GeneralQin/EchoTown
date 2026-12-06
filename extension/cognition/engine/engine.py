from __future__ import annotations

from collections import defaultdict, deque
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import random
from threading import RLock
from uuid import uuid4

from .belief import BeliefSupport, active_beliefs, make_belief
from .choices import apply_delta, validate_submission
from .correct import correction_record, reconcile_belief
from .decide import rule_decide, rule_scores, validate_proposal
from .distortion import distort
from .models import Claim, EngineError, Message, identifier, integer, json_copy, require, validate_scenario
from .phases import all_ready, pending_players
from .quantified import distort_quantified
from .templates import claim_text
from .world import World, local_claim


class Engine:
    """Synchronous, serialized state machine; the caller awaits models OUTSIDE it.

    Methods return defensive JSON copies. prepare_step reserves one context;
    commit_decision validates its exact snapshot before any action is executed.
    Optional log_dir is an integration extension; default is ./runs.
    """

    def __init__(self, scenario: dict, seed: int, mode: str, *, log_dir: str | Path | None = "runs"):
        self._lock = RLock()
        self.scenario = validate_scenario(scenario)
        integer(seed, "seed")
        require(mode in ("live", "rules"), "invalid_mode", "mode must be live/rules")
        self.seed = seed
        self.mode = mode
        self.log_dir = Path(log_dir) if log_dir is not None else None
        self.players: dict[str, dict] = {}
        self._nodes = {x["node_id"]: x for x in self.scenario["main"]["nodes"]}
        self.reset()

    def _id(self, prefix: str) -> str:
        self._counters[prefix] += 1
        return f"{prefix}_{self._counters[prefix]:04d}"

    def _begin(self, *, tick: bool = False) -> None:
        self.revision += 1
        if tick:
            self.tick += 1

    def _emit(self, kind: str, payload: dict, llm_used: bool = False) -> dict:
        self.seq += 1
        event = {"run_id": self.run_id, "seq": self.seq, "revision": self.revision,
                 "tick": self.tick, "phase": self.phase, "mode": self.mode,
                 "llm_used": llm_used, "type": kind, "payload": deepcopy(payload)}
        self._events.append(event)
        return event

    def _flush(self) -> None:
        if self.log_dir is None or self._flushed == len(self._events):
            return
        self.log_dir.mkdir(parents=True, exist_ok=True)
        path = self.log_dir / f"{self.run_id}.jsonl"
        # One writer per run. A failed batch may have written a partial final line.
        with path.open("a+b") as stream:
            stream.truncate(self._log_offset)
            for event in self._events[self._flushed:]:
                line = json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n"
                stream.write(line.encode("utf-8"))
            stream.flush()
            end = stream.tell()
        self._log_offset = end
        self._flushed = len(self._events)

    def _result(self, start: int) -> list[dict]:
        self._flush()
        return deepcopy(self._events[start:])

    def reset(self, seed: int | None = None) -> list[dict]:
        with self._lock:
            if seed is not None:
                integer(seed, "seed")
                self.seed = seed
            self._flush() if hasattr(self, "_events") else None
            self.run_id = uuid4().hex
            self.revision, self.seq, self.tick = 0, 0, 0
            self.phase, self.paused = "waiting", False
            self.llm_ok = None
            self.world = World(self.scenario)
            self._rng = random.Random(self.seed)
            self._counters = defaultdict(int)
            self._events, self._flushed, self._log_offset = [], 0, 0
            self.main_node_id = None
            self._pending = None
            self._pending_delivered = False
            self._actor_index, self._decision_count = 0, 0
            self._beliefs, self._roots = {}, {}
            self._belief_support, self._shared_support = {}, set()
            self._messages, self._observations, self._corrections = [], [], []
            self._choices, self._trait_changes, self._decisions, self._actions, self._judgments = [], [], [], [], []
            self._requests, self._chosen_nodes = {}, {}
            self._experiences = {cid: [] for cid in self.world.characters}
            self._main_belief_sources = []
            self._main_claim_observations = defaultdict(list)
            self._completed_options = set()
            self._main_observation_ids = {}
            self._evidence_seen, self._initial_seen, self._shared = set(), set(), set()
            for pid, slot in self.players.items():
                slot["ready"] = False
                char = self.world.characters[slot["char_id"]]
                char["owner_player_id"], char["controller"] = pid, pid
            self._begin()
            self._emit("control", {"operation": "reset", "seed": self.seed})
            return self._result(0)

    def join_player(self, player_id: str, char_id: str) -> list[dict]:
        with self._lock:
            identifier(player_id, "player_id")
            identifier(char_id, "char_id")
            require(self.phase == "waiting", "phase_conflict", "join only in waiting")
            require(player_id != "ai", "invalid_id", "ai is a reserved controller id")
            require(char_id in self.scenario["player_character_ids"], "forbidden", "character is not playable")
            if player_id in self.players:
                require(self.players[player_id]["char_id"] == char_id, "slot_conflict", "player already bound")
                return []
            require(len(self.players) < self.scenario["required_players"], "room_full", "room is full")
            require(not any(p["char_id"] == char_id for p in self.players.values()), "slot_conflict", "character occupied")
            start = len(self._events)
            self._begin()
            self.players[player_id] = {"player_id": player_id, "char_id": char_id, "ready": False}
            self.world.characters[char_id].update(owner_player_id=player_id, controller=player_id)
            self._emit("control", {"operation": "join", "player_id": player_id, "char_id": char_id})
            return self._result(start)

    def ready_player(self, player_id: str, run_id: str) -> list[dict]:
        with self._lock:
            require(run_id == self.run_id, "run_conflict", "refresh current run")
            require(player_id in self.players, "forbidden", "unknown player")
            require(self.phase == "waiting", "phase_conflict", "ready only in waiting")
            if self.players[player_id]["ready"]:
                return []
            start = len(self._events)
            self._begin()
            self.players[player_id]["ready"] = True
            self._emit("player_ready", {"player_id": player_id, "char_id": self.players[player_id]["char_id"]})
            if all_ready(self.players, self.scenario["required_players"]):
                self.phase = "main"
                self.main_node_id = self.scenario["main"]["start_node_id"]
                self._emit("phase_change", {"before": "waiting", "after": "main", "node_id": self.main_node_id,
                                            "choice_id": None})
                self._deliver_main_memories(self.scenario["main"].get("opening_observations", []), None)
                self._deliver_main_memories(self._nodes[self.main_node_id].get("observations", []), self.main_node_id)
            return self._result(start)

    def _pending_players(self) -> list[str]:
        if self.phase != "main":
            return []
        return pending_players(self._nodes[self.main_node_id], self.players, self._choices)

    def current_choice(self, player_id: str) -> dict | None:
        with self._lock:
            require(player_id in self.players, "forbidden", "unknown player")
            if self.phase != "main":
                return None
            node = self._nodes[self.main_node_id]
            cid = self.players[player_id]["char_id"]
            pending = self._pending_players()
            return {"run_id": self.run_id, "revision": self.revision, "phase": self.phase,
                    "node_id": node["node_id"], "prompt": node["prompt"],
                    "options": [{"option_id": x["option_id"], "label": x["label"]}
                                for x in node["options_by_player"].get(cid, [])],
                    "submitted": (player_id, node["node_id"]) in self._chosen_nodes,
                    "waiting_for_players": pending}

    def submit_choice(self, submission: dict) -> list[dict]:
        with self._lock:
            request = validate_submission(submission)
            require(request["run_id"] == self.run_id, "run_conflict", "choice belongs to another run")
            pid = request["player_id"]
            require(pid in self.players, "forbidden", "unknown player")
            key = (pid, request["request_id"])
            signature = {k: v for k, v in request.items() if k != "expected_revision"}
            # Successful retry is checked BEFORE phase/revision; return original events.
            if key in self._requests:
                original, events = self._requests[key]
                require(signature == original, "request_conflict", "request id reused with different content")
                self._flush()
                return deepcopy(events)
            choice_key = (pid, request["node_id"])
            if choice_key in self._chosen_nodes:
                original = self._chosen_nodes[choice_key]
                require(original["option_id"] == request["option_id"], "choice_conflict", "node already has different choice")
                events = deepcopy(self._requests[(pid, original["request_id"])][1])
                self._requests[key] = (signature, deepcopy(events))
                self._flush()
                return events
            require(self.phase == "main", "phase_conflict", "choices only in main")
            require(not self.paused, "paused", "main choices disabled while paused")
            require(request["expected_revision"] == self.revision, "revision_conflict", "refresh current choice")
            require(request["node_id"] == self.main_node_id, "node_conflict", "not the current node")
            require(pid in self._pending_players(), "forbidden", "player is not required at this node")
            cid = self.players[pid]["char_id"]
            node = self._nodes[self.main_node_id]
            options = {x["option_id"]: x for x in node["options_by_player"].get(cid, [])}
            require(request["option_id"] in options, "invalid_option", "unknown option for this player")
            option = options[request["option_id"]]
            start = len(self._events)
            self._begin(tick=True)
            choice = {"choice_id": self._id("choice"), "run_id": self.run_id,
                      "player_id": pid, "char_id": cid, "node_id": self.main_node_id,
                      "option_id": option["option_id"], "request_id": request["request_id"], "tick": self.tick}
            self._choices.append(choice)
            self._chosen_nodes[choice_key] = choice
            self._emit("player_choice", choice)
            char = self.world.characters[cid]
            before = deepcopy(char["traits"])
            char["traits"] = apply_delta(before, option["trait_delta"])
            change = {"change_id": self._id("change"), "char_id": cid, "choice_id": choice["choice_id"],
                      "before": before, "requested_delta": deepcopy(option["trait_delta"]),
                      "after": deepcopy(char["traits"]), "tick": self.tick}
            self._trait_changes.append(change)
            self._emit("trait_change", change)
            if self.scenario.get("memory_transfer", {}).get("own_choices", True):
                self._experiences[cid].append({"kind": "choice", "choice_id": choice["choice_id"],
                                               "label": option["label"], "before": before,
                                               "after": deepcopy(char["traits"])})
            if not self._pending_players():
                next_node = node["next_node_id"]
                if next_node is None:
                    self._enter_branch(choice)
                else:
                    self.main_node_id = next_node
                    self._emit("control", {"operation": "main_node", "before": node["node_id"], "after": next_node})
                    self._deliver_main_memories(self._nodes[next_node].get("observations", []), next_node)
            events = self._events[start:]
            self._requests[key] = (signature, events)
            self._flush()
            return deepcopy(events)

    def _deliver_main_memories(self, entries: list, node_id: str | None) -> None:
        for entry in entries:
            for holder in entry["holders"]:
                key = (holder, node_id, entry["observation_key"])
                if key in self._main_observation_ids:
                    continue
                memory = {"kind": "main_observation", "observation_id": self._id("main_obs"),
                          "holder": holder, "node_id": node_id, "text": entry["text"],
                          "epistemic_status": "presented_content_not_verified_truth", "tick": self.tick}
                self._main_observation_ids[key] = memory["observation_id"]
                self._emit("observe", memory)
                if self.scenario.get("memory_transfer", {}).get("own_observations", True):
                    self._experiences[holder].append(deepcopy(memory))
                    if entry.get("belief_claims"):
                        self._main_belief_sources.append((memory, entry["belief_claims"]))

    def _enter_branch(self, choice: dict) -> None:
        self.phase, self.main_node_id = "branch", None
        for cid, char in self.world.characters.items():
            char["branch_start_traits"] = deepcopy(char["traits"])
            if char["controller"] != "ai":
                before = char["controller"]
                char["controller"] = "ai"
                self._emit("handoff", {"char_id": cid, "before": before, "after": "ai", "reason": "phase_transition"})
        self._emit("phase_change", {"before": "main", "after": "branch", "node_id": choice["node_id"],
                                    "choice_id": choice["choice_id"]})
        self._deliver_main_beliefs()
        self._deliver_initial()

    def _deliver_main_beliefs(self) -> None:
        for memory, entries in self._main_belief_sources:
            for entry in entries:
                raw = {"certainty": "seen", **entry["claim"]}
                claim = Claim.model_validate(raw).to_dict()
                root = entry["claim_id"]
                self._main_claim_observations[root].append(memory)
                belief = make_belief(self._id("belief"), memory["holder"], claim, self.tick,
                                     confidence=entry.get("confidence", .8))
                support = BeliefSupport.observed(claim, raw.keys(), ("main_source", root), belief["confidence"])
                self._install_belief(belief, root, {"kind": "observation", "id": memory["observation_id"]}, support)
        self._main_belief_sources.clear()

    def _deliver_initial(self) -> None:
        for index, config in enumerate(self.scenario["branch"]["observations"]):
            fact = self.world.facts[config["fact_id"]]
            if index in self._initial_seen or fact["tick"] > self.tick:
                continue
            ref = config.get("main_observation")
            source_id = None
            if ref:
                if not self.scenario.get("memory_transfer", {}).get("own_observations", True):
                    continue
                source_id = self._main_observation_ids.get((config["holder"], ref["node_id"], ref["observation_key"]))
                if source_id is None:
                    continue
            self._initial_seen.add(index)
            self._observe(config, initial=True, main_observation_id=source_id)

    def _observe(self, config: dict, *, initial: bool = False, main_observation_id: str | None = None) -> dict:
        fact = self.world.facts[config["fact_id"]]
        visible = config["slots"]
        claim = local_claim(fact, visible, config.get("certainty", "seen"))
        obs = {"observation_id": self._id("obs"), "holder": config["holder"], "fact_id": fact["fact_id"],
               "tick": self.tick, "claim": claim, "visible_slots": deepcopy(visible),
               "initial": initial, "evidence_id": config.get("evidence_id"),
               "gaps": [{"slot": k, "before": deepcopy(fact["claim"][k]), "after": deepcopy(claim.get(k))}
                        for k in fact["claim"] if (k not in visible and k != "certainty")
                        or fact["claim"][k] != claim.get(k)]}
        if main_observation_id is not None:
            obs["main_observation_id"] = main_observation_id
        if "origin_id" in config:
            obs["origin_id"] = config["origin_id"]
        self._observations.append(obs)
        self._emit("observe", obs)
        belief = make_belief(self._id("belief"), config["holder"], claim, self.tick,
                             confidence=config.get("confidence", .8))
        origin = ("witness", config["holder"]) if initial else ("evidence", config["evidence_id"])
        if "origin_id" in config:
            origin = ("document", config["origin_id"])
        support = BeliefSupport.observed(claim, visible, origin, belief["confidence"])
        held = self._install_belief(belief, fact["fact_id"], {"kind": "observation", "id": obs["observation_id"]},
                                    support)
        if self.scenario.get("memory_transfer", {}).get("own_observations", True):
            experience = {"kind": "observation", "observation_id": obs["observation_id"], "claim": deepcopy(claim)}
            if main_observation_id is not None:
                experience["main_observation_id"] = main_observation_id
            self._experiences[config["holder"]].append(experience)
        return held

    def _install_belief(self, new: dict, root: str, evidence: dict, support: BeliefSupport) -> dict:
        old = next((b for b in active_beliefs(self._beliefs, new["holder"])
                    if self._roots[b["belief_id"]] == root), None)
        correction = None
        if old:
            old_id = old["belief_id"]
            previous = self._belief_support[old_id]
            claim, merged, conflict = reconcile_belief(old, new, previous, support)
            if merged.slots == previous.slots and merged.local_slots == previous.local_slots and claim == old["claim"]:
                self._belief_support[old_id] = merged
                self._emit("belief_change", {"char_id": old["holder"], "belief_id": old_id,
                                              "before": old, "after": old, "trigger": evidence,
                                              "reason": "conflict_retained" if conflict else "duplicate_not_independent"})
                return old

            before = deepcopy(old)
            new["claim"], new["confidence"] = claim, merged.confidence()
            # An unchanged claim still has the same representative source.
            if claim == old["claim"] and merged.local_slots == previous.local_slots:
                for field in ("kind", "source_msg", "source_char", "depth", "trust_in_source"):
                    new[field] = old[field]
            old["status"], old["updated_tick"] = "superseded", self.tick
            self._emit("belief_change", {"char_id": old["holder"], "belief_id": old_id,
                                          "before": before, "after": old, "trigger": evidence})
            # A document can strengthen a verified field while an unrelated,
            # weaker field still determines the belief's overall confidence.
            verified_slots = sorted(
                slot for slot in support.local_slots
                if any(origin[0] == "document" for origin in support.slots[slot])
                and (slot not in previous.local_slots or merged.slots[slot] != previous.slots.get(slot))
            )
            if (claim != before["claim"] or verified_slots
                    or (support.local_slots and new["confidence"] != before["confidence"])):
                correction = correction_record(self._id("corr"), before, new, evidence, self.tick)
                if verified_slots:
                    correction["verified_slots"] = verified_slots
            support = merged

        self._beliefs[new["belief_id"]] = new
        self._roots[new["belief_id"]] = root
        self._belief_support[new["belief_id"]] = support
        self._emit("belief_change", {"char_id": new["holder"], "belief_id": new["belief_id"],
                                      "before": None, "after": new, "trigger": evidence})
        if correction:
            self._corrections.append(correction)
            self._emit("correction", correction)
        return new

    def _action_requirements(self, cfg: dict, cid: str, known: list[dict],
                             known_evidence: set, known_people: set) -> list[str] | None:
        conditions = cfg["conditions"]
        turn = self._decision_count + 1
        if turn < conditions.get("from_turn", 1) or turn > conditions.get("through_turn", turn):
            return None
        if conditions.get("once") and (cid, cfg["option_id"]) in self._completed_options:
            return None
        char = self.world.characters[cid]
        if not set(conditions.get("required_tags", [])) <= set(char["tags"]):
            return None
        if not set(conditions.get("known_evidence", [])) <= known_evidence:
            return None
        target = cfg.get("target")
        if conditions.get("target_known") and target not in known_people:
            return None
        if conditions.get("target_present") and self.world.characters[target]["location"] != char["location"]:
            return None
        required = []
        for requirement in conditions.get("beliefs", []):
            matches = (belief for belief in known
                       if belief["confidence"] >= requirement.get("min_confidence", 0)
                       and belief["kind"] == requirement.get("kind", belief["kind"])
                       and all(belief["claim"].get(slot) == value
                               and (slot == "certainty" or slot in self._belief_support[belief["belief_id"]].slots)
                               for slot, value in requirement["claim"].items()))
            best = max(matches, key=lambda belief: belief["confidence"], default=None)
            if best is None:
                return None
            required.append(best["belief_id"])
        return list(dict.fromkeys(required))

    def _candidate_actions(self, cid: str) -> list[dict]:
        branch = self.scenario["branch"]
        types = set(branch["allowed_action_types"])
        char = self.world.characters[cid]
        location = char["location"]
        result = [{"option_id": "wait", "type": "wait", "target": None, "place": None,
                   "source_belief": None, "description": "等待"}]
        known = active_beliefs(self._beliefs, cid)
        if "share" in types:
            for belief in known:
                fingerprint = self._share_fingerprint(belief)
                for target, other in self.world.characters.items():
                    if (target != cid and other["location"] == location
                            and (cid, target, *fingerprint) not in self._shared_support):
                        result.append({"option_id": f"share:{belief['belief_id']}:{target}", "type": "share",
                                       "target": target, "place": location,
                                       "source_belief": belief["belief_id"], "description": "向在场角色转述已有信息"})
        accessible_evidence = [config for config in branch.get("evidence", [])
                               if config["holder"] == cid and config.get("known", False)
                               and config.get("available_tick", 0) <= self.tick]
        evidence = []
        if "verify" in types:
            evidence = [config for config in accessible_evidence if config["evidence_id"] not in self._evidence_seen]
            for config in evidence:
                if config["place"] == location and self.world.facts[config["fact_id"]]["tick"] <= self.tick:
                    result.append({"option_id": f"verify:{config['evidence_id']}", "type": "verify",
                                   "target": config["evidence_id"], "place": config["place"], "source_belief": None,
                                   "description": config["description"]})
        if "move" in types:
            locations = self.scenario["locations"]
            open_locations = [loc for loc in locations if isinstance(loc, str)]
            neighbors = {loc: open_locations for loc in open_locations}
            neighbors.update({loc["location_id"]: loc.get("neighbors", [])
                              for loc in locations if isinstance(loc, dict)})
            routes = self._evidence_routes(neighbors, evidence) if evidence else {}
            for destination in neighbors[location]:
                if destination == location:
                    continue
                target = None
                description = f"前往公开地点 {destination}"
                if destination in routes and routes[destination][0] < routes[location][0]:
                    _, goal = routes[destination]
                    target = goal["evidence_id"]
                    description += f"，接近位于 {goal['place']} 的已知证据"
                result.append({"option_id": f"move:{destination}", "type": "move", "target": target,
                               "place": destination, "source_belief": None, "description": description})
        known_evidence = {config["evidence_id"] for config in accessible_evidence}
        known_people = set(self.scenario.get("known_relations", {}).get(cid, {})) | {cid}
        for belief in known:
            known_people.update((belief["claim"]["actor"], belief["claim"]["object"], belief["source_char"]))
        for cfg in branch.get("actions", []):
            if cfg.get("actor") not in (None, cid) or (cfg.get("place") and cfg["place"] != location):
                continue
            guard = cfg.get("requires_belief")
            matched = max((b for b in known if guard and b["claim"].get(guard["slot"]) == guard["equals"]),
                          key=lambda b: b["confidence"], default=None)
            if guard and not matched:
                continue
            required = [matched["belief_id"]] if matched else []
            if "conditions" in cfg:
                additional = self._action_requirements(cfg, cid, known, known_evidence, known_people)
                if additional is None:
                    continue
                required = list(dict.fromkeys(required + additional))
            action = {"option_id": cfg["option_id"], "type": cfg["type"], "target": cfg.get("target"),
                      "place": cfg.get("place"), "source_belief": required[0] if required else None,
                      "description": cfg["description"]}
            if "conditions" in cfg and required:
                action["required_belief_ids"] = required
            result.append(action)
        used_ids = {action["option_id"] for action in result if len(action["option_id"]) <= 160}
        for action in result:
            original = action["option_id"]
            if len(original) <= 160:
                continue
            # This reserved form cannot collide with a normal share:belief_… option.
            digest = sha256(original.encode("utf-8", errors="surrogatepass")).hexdigest()
            compact = f"share:compact:{action['type']}:{digest}"
            option_id = compact
            suffix = 0
            while option_id in used_ids:
                suffix += 1
                option_id = f"{compact}:{suffix}"
            action["option_id"] = option_id
            used_ids.add(option_id)
        if "candidate_preferences" in branch:
            defaults = branch.get("decision_preferences", {})
            # A local claim filter is more specific than a listener-only preference.
            # Within each group, later configuration entries override earlier ones.
            preferences = sorted(branch["candidate_preferences"], key=lambda p: "source_claim" in p)
            beliefs = {belief["belief_id"]: belief for belief in known}
            for action in result:
                weights = dict(defaults.get(action["type"], {}))
                for preference in preferences:
                    if preference["type"] != action["type"]:
                        continue
                    field = "option_id" if "option_id" in preference else "target"
                    if action[field] != preference[field]:
                        continue
                    if "source_claim" in preference:
                        belief = beliefs[action["source_belief"]]
                        support = self._belief_support[belief["belief_id"]].slots
                        if not all(belief["claim"][key] == value and (key == "certainty" or key in support)
                                   for key, value in preference["source_claim"].items()):
                            continue
                    weights.update(preference["weights"])
                action["trait_weights"] = weights
        return result

    @staticmethod
    def _evidence_routes(neighbors: dict, evidence: list[dict]) -> dict:
        """Find the distance and destination of the nearest known evidence from each place."""
        incoming = defaultdict(list)
        for origin, destinations in neighbors.items():
            for destination in destinations:
                incoming[destination].append(origin)
        routes = {config["place"]: (0, config) for config in evidence}
        pending = deque(routes)
        while pending:
            destination = pending.popleft()
            distance, goal = routes[destination]
            for origin in incoming[destination]:
                if origin not in routes:
                    routes[origin] = (distance + 1, goal)
                    pending.append(origin)
        return routes

    def prepare_step(self, manual: bool = False) -> dict | None:
        with self._lock:
            require(type(manual) is bool, "invalid_input", "manual must be bool")
            if self.phase != "branch" or (self.paused and not manual):
                return None
            if self._pending is not None:
                if self._pending_delivered or self._pending["manual"] != manual:
                    return None
                self._flush()
                self._pending_delivered = True
                return deepcopy(self._pending)
            require(not manual or self.paused, "manual_requires_pause", "manual step requires paused branch")
            self._begin()
            self._deliver_initial()
            ids = list(self.world.characters)
            cid = ids[self._actor_index % len(ids)]
            char = self.world.characters[cid]
            context = {"run_id": self.run_id, "revision": self.revision, "decision_id": self._id("decision"),
                       "manual": manual, "phase": self.phase,
                       "character": {k: deepcopy(char[k]) for k in ("char_id", "name", "role", "persona_zh", "tags", "traits", "location")},
                       "trait_schema": deepcopy(self.scenario["trait_schema"]),
                       "beliefs": deepcopy(active_beliefs(self._beliefs, cid)),
                       "judgments": deepcopy([j for j in self._judgments if j["holder"] == cid]),
                       "recent_experiences": deepcopy(self._experiences[cid][-20:]),
                       "known_relations": deepcopy(self.scenario.get("known_relations", {}).get(cid, {})),
                       "allowed_actions": self._candidate_actions(cid)}
            if "decision_preferences" in self.scenario["branch"]:
                context["decision_preferences"] = deepcopy(self.scenario["branch"]["decision_preferences"])
            self._pending = deepcopy(context)
            self._pending_delivered = False
            self._emit("control", {"operation": "decision_pending", "decision_id": context["decision_id"],
                                   "char_id": cid, "manual": manual})
            self._flush()
            self._pending_delivered = True
            return deepcopy(context)

    def _check_context(self, context: dict) -> None:
        require(isinstance(context, dict), "stale_decision", "decision context must be object")
        require(context.get("run_id") == self.run_id and context.get("revision") == self.revision,
                "stale_decision", "run or revision changed")
        try:
            matches = json.dumps(context, sort_keys=True, ensure_ascii=False, allow_nan=False) == json.dumps(
                self._pending, sort_keys=True, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError, OverflowError):
            matches = False
        require(self.phase == "branch" and self._pending is not None
                and matches, "stale_decision", "pending context mismatch/modified")
        require(not self.paused or context["manual"], "stale_decision", "automatic decision paused")

    def context_is_current(self, context: dict) -> bool:
        """C can cheaply discard late gateway failures before requesting fallback."""
        with self._lock:
            try:
                self._check_context(context)
                return True
            except EngineError:
                return False

    def _record_decision(self, context, proposal, source, attempt, status, reason=None):
        record = {"decision_id": context["decision_id"], "attempt": attempt,
                  "actor": context["character"]["char_id"], "context_revision": context["revision"],
                  "traits_used": deepcopy(context["character"]["traits"]),
                  "belief_ids_used": [b["belief_id"] for b in context["beliefs"]],
                  "allowed_option_ids": [a["option_id"] for a in context["allowed_actions"]],
                  "proposal": deepcopy(proposal), "decision_source": source, "validation_status": status,
                  "rejection_reason": reason, "executed_action_id": None, "tick": self.tick,
                  "explanation_source": "llm" if source == "llm" else "template"}
        requirements = {action["option_id"]: action["required_belief_ids"]
                        for action in context["allowed_actions"] if action.get("required_belief_ids")}
        if requirements:
            record["candidate_requirements"] = deepcopy(requirements)
        if any("trait_weights" in action for action in context["allowed_actions"]):
            record["candidate_trait_weights"] = {
                action["option_id"]: deepcopy(action["trait_weights"])
                for action in context["allowed_actions"] if "trait_weights" in action}
        if source == "rules":
            record["rule_scores"] = rule_scores(context)
        self._decisions.append(record)
        return record

    def commit_decision(self, context: dict, proposal: dict, source: str, *, elapsed_ms: int | None = None) -> list[dict]:
        with self._lock:
            self._check_context(context)
            if elapsed_ms is not None:
                integer(elapsed_ms, "elapsed_ms")
            require(source in ("llm", "rules"), "invalid_source", "decision_source")
            require((self.mode == "live" and source == "llm") or (self.mode == "rules" and source == "rules"),
                    "source_conflict", "decision source does not match current mode")
            try:
                validated = validate_proposal(context, proposal)
            except EngineError as exc:
                if source != "llm":
                    raise
                return self._commit_fallback(context, exc.code, elapsed_ms)
            start = len(self._events)
            self._begin(tick=True)
            record = self._record_decision(context, validated, source, 1, "accepted")
            if source == "llm":
                self.llm_ok = True
            self._execute(context, validated, record)
            return self._result(start)

    def fail_decision(self, context: dict, reason: str = "unavailable", *, elapsed_ms: int | None = None) -> list[dict]:
        """C's gateway-failure adapter; pass an error CODE, never raw provider text."""
        with self._lock:
            self._check_context(context)
            if elapsed_ms is not None:
                integer(elapsed_ms, "elapsed_ms")
            require(self.mode == "live", "source_conflict", "fallback requires live pending decision")
            known = {"timeout", "unavailable", "rate_limit", "authentication", "invalid_json", "invalid_proposal"}
            return self._commit_fallback(context, reason if isinstance(reason, str) and reason in known else "unavailable", elapsed_ms)

    def _commit_fallback(self, context: dict, reason: str, elapsed_ms: int | None) -> list[dict]:
        # Validate fallback before modifying state. One transaction, two attempts.
        fallback = validate_proposal(context, rule_decide(context))
        start = len(self._events)
        self._begin(tick=True)
        rejected = self._record_decision(context, None, "llm", 1, "rejected", reason)
        self._emit("decision", rejected)
        self.mode, self.llm_ok = "rules", False
        self._emit("llm_fallback", {"decision_id": context["decision_id"], "attempt": 1,
                                    "reason": reason, "elapsed_ms": elapsed_ms, "before": "live", "after": "rules"})
        record = self._record_decision(context, fallback, "rules", 2, "accepted")
        self._execute(context, fallback, record)
        return self._result(start)

    def _execute(self, context: dict, proposal: dict, record: dict) -> None:
        cid = context["character"]["char_id"]
        selected = next(a for a in context["allowed_actions"] if a["option_id"] == proposal["selected_option_id"])
        action = {"action_id": self._id("action"), "actor": cid,
                  **{k: deepcopy(selected[k]) for k in ("type", "target", "place", "source_belief")},
                  "because": deepcopy(proposal["basis"]), "decision_id": context["decision_id"],
                  "decision_source": record["decision_source"], "tick": self.tick,
                  "result": {}, "status": "executed"}
        record["executed_action_id"] = action["action_id"]
        self._emit("decision", record, record["decision_source"] == "llm")
        for raw in proposal["judgments"]:
            judgment = {"judgment_id": self._id("judgment"), "holder": cid, **deepcopy(raw),
                        "decision_id": context["decision_id"], "tick": self.tick}
            self._judgments.append(judgment)
            self._emit("judgment", judgment, record["decision_source"] == "llm")
        kind = selected["type"]
        if kind == "share":
            action["result"] = self._share(cid, selected, context["decision_id"])
        elif kind == "verify":
            config = next(e for e in self.scenario["branch"]["evidence"] if e["evidence_id"] == selected["target"])
            self._evidence_seen.add(config["evidence_id"])
            belief = self._observe(config)
            action["result"] = {"evidence_id": config["evidence_id"], "belief_id": belief["belief_id"]}
        elif kind == "move":
            before = self.world.characters[cid]["location"]
            self.world.characters[cid]["location"] = selected["place"]
            action["result"] = {"before": before, "after": selected["place"]}
        elif kind in ("act", "finish"):
            config = next(a for a in self.scenario["branch"].get("actions", []) if a["option_id"] == selected["option_id"])
            if config.get("conditions", {}).get("once"):
                self._completed_options.add((cid, selected["option_id"]))
            effect = config.get("effect", {})
            if effect:
                key = effect["resource"]
                before = self.world.resources.get(key, 0.)
                self.world.resources[key] = before + effect["delta"]
                action["result"] = {"resource": key, "before": before, "after": self.world.resources[key]}
            else:
                action["result"] = {"completed": True}
        else:
            action["result"] = {"waited": True}
        self._actions.append(action)
        self._emit("action", action, record["decision_source"] == "llm")
        experience_result = {"msg_id": action["result"]["msg_id"]} if kind == "share" else action["result"]
        self._experiences[cid].append({"kind": "action", "action_id": action["action_id"],
                                      "type": kind, "option_id": selected["option_id"],
                                      "target": selected["target"], "result": deepcopy(experience_result)})
        self._pending = None
        self._decision_count += 1
        self._actor_index += 1
        if kind == "finish" or self._finished():
            self.phase = "finished"
            self._emit("phase_change", {"before": "branch", "after": "finished", "node_id": None, "choice_id": None})

    def _share_fingerprint(self, belief: dict) -> tuple:
        belief_id = belief["belief_id"]
        claim = json.dumps(belief["claim"], sort_keys=True, ensure_ascii=False)
        return claim, self._roots[belief_id], self._belief_support[belief_id].signature()

    def _share(self, cid: str, selected: dict, decision_id: str) -> dict:
        source = self._beliefs[selected["source_belief"]]
        target = selected["target"]
        fingerprint = self._share_fingerprint(source)
        self._shared.add((cid, target, fingerprint[0]))
        self._shared_support.add((cid, target, *fingerprint))
        root = self._roots[source["belief_id"]]
        params = self.scenario.get("distortion_params", {})
        if root in self._main_claim_observations:
            params = {**params, "infer_values": {}}
        quantified = params.get("quantified", {})
        profile = quantified.get("profiles", {}).get(root)
        inputs = None
        if profile is None:
            claim, operations, diff = distort(source, self.world.characters[cid]["traits"], params, self._rng)
        else:
            claim, operations, diff, inputs = distort_quantified(source, quantified, profile, cid, target, self._rng)
        message = Message(self._id("msg"), self.tick, root,
                          source["source_msg"], source["belief_id"], claim, operations, "told",
                          claim_text(claim), "template", decision_id, cid, target).to_dict()
        trust = self.scenario.get("known_relations", {}).get(target, {}).get(cid, .7)
        support = self._belief_support[source["belief_id"]].transmitted(diff, trust)
        new = make_belief(self._id("belief"), target, claim, self.tick, kind="heard",
                          source_msg=message["msg_id"], source_char=cid, depth=source["depth"] + 1,
                          confidence=support.confidence(), trust=trust)
        held = self._install_belief(new, message["root_fact"], {"kind": "msg", "id": message["msg_id"]}, support)
        if inputs is not None:
            message["distortion_inputs"] = inputs
        message["diff"], message["listener_belief"] = diff, held["belief_id"]
        self._messages.append(message)
        self._emit("message", message)
        self._experiences[target].append({"kind": "message", "msg_id": message["msg_id"],
                                          "from": cid, "claim": deepcopy(claim)})
        return {"msg_id": message["msg_id"], "listener_belief": held["belief_id"]}

    def _finished(self) -> bool:
        branch = self.scenario["branch"]
        if self._decision_count >= branch["max_decisions"]:
            return True
        end = branch.get("end_condition")
        if not end:
            return False
        if end["type"] == "action_count":
            return sum(a["type"] == end["action_type"] for a in self._actions) >= end["count"]
        informed = {b["holder"] for b in self._beliefs.values()
                    if b["status"] == "active" and self._roots[b["belief_id"]] == end["fact_id"]}
        return informed == self.world.characters.keys()

    def set_paused(self, paused: bool) -> list[dict]:
        with self._lock:
            require(type(paused) is bool, "invalid_input", "paused must be bool")
            if self.paused == paused:
                return []
            start = len(self._events)
            self._begin()
            self.paused = paused
            self._cancel_pending("pause_changed")
            self._emit("control", {"operation": "pause", "paused": paused})
            return self._result(start)

    def _cancel_pending(self, reason: str) -> None:
        if self._pending:
            self._emit("control", {"operation": "cancel_decision", "decision_id": self._pending["decision_id"],
                                   "reason": reason})
            self._pending = None

    def set_mode(self, mode: str) -> list[dict]:
        with self._lock:
            require(mode in ("live", "rules"), "invalid_mode", "mode must be live/rules")
            if self.mode == mode:
                return []
            start = len(self._events)
            before = self.mode
            self._begin()
            self._cancel_pending("mode_changed")
            self.mode = mode
            self._emit("control", {"operation": "mode", "before": before, "after": mode})
            return self._result(start)

    def snapshot(self) -> dict:
        with self._lock:
            pending = self._pending
            return deepcopy({"run_id": self.run_id, "revision": self.revision, "seq": self.seq,
                             "tick": self.tick, "phase": self.phase, "paused": self.paused, "mode": self.mode,
                             "llm_ok": self.llm_ok,
                             "decision_pending": {"decision_id": pending["decision_id"],
                                                  "char_id": pending["character"]["char_id"],
                                                  "manual": pending["manual"], "status": "pending"} if pending else None,
                             "required_players": self.scenario["required_players"],
                             "players": [{**p, "choice_submitted": (pid, self.main_node_id) in self._chosen_nodes}
                                         for pid, p in self.players.items()],
                             "characters": [{**{k: c[k] for k in ("char_id", "name", "owner_player_id", "controller", "location")},
                                             "action_now": next((a for a in reversed(self._actions) if a["actor"] == cid), None)}
                                            for cid, c in self.world.characters.items()],
                             "main_node_id": self.main_node_id, "pending_players": self._pending_players(),
                             "new_events": [], "resources": self.world.resources})

    def lens_character(self, char_id: str) -> dict:
        with self._lock:
            require(char_id in self.world.characters, "not_found", "unknown character")
            decisions = [d for d in self._decisions if d["actor"] == char_id]
            latest = deepcopy(decisions[-1]) if decisions else None
            if latest:
                latest["decision_input_summary"] = {"traits": deepcopy(latest["traits_used"]),
                                                     "belief_ids": latest["belief_ids_used"],
                                                     "allowed_option_ids": latest["allowed_option_ids"]}
            changes = [e for e in self._events if e["type"] in ("trait_change", "belief_change", "correction", "phase_change", "judgment")
                       and (e["type"] == "phase_change" or e["payload"].get("char_id", e["payload"].get("holder")) == char_id)]
            beliefs = [{**deepcopy(b), "claim_text": claim_text(b["claim"])}
                       for b in self._beliefs.values() if b["holder"] == char_id]
            return deepcopy({"run_id": self.run_id, "phase": self.phase,
                             "char": self.world.characters[char_id],
                             "trait_changes": [x for x in self._trait_changes if x["char_id"] == char_id],
                             "own_choices": [{**x, "label": next(o["label"] for o in self._nodes[x["node_id"]]["options_by_player"][char_id]
                                                                 if o["option_id"] == x["option_id"])}
                                             for x in self._choices if x["char_id"] == char_id],
                             "beliefs": beliefs,
                             "judgments": [x for x in self._judgments if x["holder"] == char_id],
                             "experiences": self._experiences[char_id],
                             "latest_decision": latest,
                             # Selection and execution are atomic; there is no queued action.
                             "next_action": None,
                             "recent_changes": changes[-30:]})

    def lens_chain(self, fact_id: str) -> dict:
        with self._lock:
            main = self._main_claim_observations.get(fact_id)
            require(main or fact_id in self.world.facts, "not_found", "unknown fact or main claim")
            messages = [m for m in self._messages if m["root_fact"] == fact_id]
            chain = {"run_id": self.run_id, "fact": self.world.facts.get(fact_id),
                     "initial_observations": [o for o in self._observations if o["fact_id"] == fact_id and o["initial"]],
                     "hops": [{**m, "claim_text": claim_text(m["claim"])} for m in messages],
                     "corrections": [c for c in self._corrections if self._roots.get(c["belief_id"]) == fact_id]}
            if main:
                chain.update(main_claim_id=fact_id, main_observations=main)
            return deepcopy(chain)

    def log(self, since_seq: int = 0, *, run_id: str | None = None) -> list[dict]:
        with self._lock:
            if run_id is not None:
                require(run_id == self.run_id, "run_conflict", "refresh current run")
            integer(since_seq, "since_seq")
            return deepcopy([e for e in self._events if e["seq"] > since_seq])
