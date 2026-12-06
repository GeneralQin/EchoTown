"""Technical double for C1 transport tests while the A engine is unavailable."""

from copy import deepcopy
from uuid import uuid4


class FixtureError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


CHARACTERS = (
    ("mayor", "镇长", "town_hall"),
    ("guard", "守卫", "gate"),
    ("resident", "居民", "square"),
    ("teacher", "教师", "school"),
    ("doctor", "医生", "clinic"),
)
SCHEMA = [
    {"key": key, "label": label, "left_pole": left, "right_pole": right}
    for key, label, left, right in (
        ("A", "利他倾向", "个人利益优先", "集体利益优先"),
        ("R", "风险偏好", "保守", "激进"),
        ("T", "信任倾向", "怀疑", "信任"),
        ("D", "决策", "理性", "感性"),
        ("C", "自主倾向", "服从", "独立"),
        ("E", "情绪与冲突应对", "回避缓和", "直接对抗"),
    )
]
OPTIONS = [{"option_id": letter.lower(), "label": f"测试选项 {letter}"} for letter in "ABCD"]
NODES = [{"node_id": f"fixture-round-{number}", "title": f"接线测试 · 第 {number} 轮"} for number in range(1, 6)]


class FixtureEngine:
    def __init__(self, technical_branch=False):
        self.technical_branch = technical_branch
        self.scenario = {
            "player_character_ids": ["resident", "teacher"],
            "trait_schema": SCHEMA,
            "main": {"nodes": NODES},
        }
        self.players = {}
        self.reset()

    def reset(self, seed=None, *, clear_players=False):
        self.run_id = uuid4().hex
        self.revision = 0
        self.tick = 0
        self.phase = "waiting"
        self.paused = False
        self.mode = "rules"
        self.round = 0
        self.events = []
        self.choices = {}
        self.decision_pending = None
        self.prepared_context = None
        self.decision_count = 0
        self.traits = {char_id: {item["key"]: 0.5 for item in SCHEMA} for char_id, _, _ in CHARACTERS}
        self.branch_traits = None
        self.latest = {}
        self.actions = {}
        if clear_players:
            self.players.clear()
        for player in self.players.values():
            player["ready"] = False
        return self._record(("control", {"operation": "reset"}))

    def _record(self, *items):
        self.revision += 1
        batch = []
        for kind, payload in items:
            event = {"run_id": self.run_id, "revision": self.revision, "seq": len(self.events) + 1,
                     "tick": self.tick, "phase": self.phase, "mode": self.mode, "type": kind,
                     "llm_used": (payload.get("decision_source") == "llm" and
                                  payload.get("validation_status") != "rejected"), "payload": deepcopy(payload)}
            self.events.append(event)
            batch.append(event)
        return deepcopy(batch)

    def _node(self):
        return NODES[self.round]["node_id"] if self.phase == "main" else None

    def _pending_players(self):
        node = self._node()
        return [pid for pid in self.players if node and (pid, node) not in self.choices]

    def _character(self, char_id, name, location):
        owner = next((pid for pid, player in self.players.items() if player["char_id"] == char_id), None)
        return {"char_id": char_id, "name": name, "role": name, "owner_player_id": owner,
                "controller": owner if owner and self.phase in {"waiting", "main"} else "ai",
                "location": location, "action_now": self.actions.get(char_id)}

    def snapshot(self):
        node = self._node()
        return {
            "run_id": self.run_id, "revision": self.revision, "seq": len(self.events), "tick": self.tick,
            "phase": self.phase, "paused": self.paused, "mode": self.mode, "llm_ok": False,
            "required_players": 2, "decision_pending": deepcopy(self.decision_pending),
            "players": [{**player, "choice_submitted": (pid, node) in self.choices}
                        for pid, player in self.players.items()],
            "characters": [self._character(*row) for row in CHARACTERS],
            "main_node_id": node, "pending_players": self._pending_players(), "new_events": [],
        }

    def join_player(self, player_id, char_id):
        player = self.players.get(player_id)
        if self.phase != "waiting":
            raise FixtureError("wrong_phase", "只可在大厅选角")
        if player and player["char_id"] == char_id:
            return []
        if char_id not in self.scenario["player_character_ids"]:
            raise FixtureError("invalid_character", "角色不可供玩家选择")
        if any(other["char_id"] == char_id for other in self.players.values()):
            raise FixtureError("character_taken", "该角色已被占用")
        self.players[player_id] = {"player_id": player_id, "char_id": char_id, "ready": False}
        return self._record(("control", {"operation": "join", "player_id": player_id, "char_id": char_id}))

    def leave_player(self, player_id):
        if self.phase != "waiting":
            raise FixtureError("wrong_phase", "只可在大厅取消选择")
        player = self.players.pop(player_id, None)
        if player is None:
            return []
        return self._record(("control", {"operation": "leave", "player_id": player_id, "char_id": player["char_id"]}))

    def ready_player(self, player_id, run_id):
        if run_id != self.run_id:
            raise FixtureError("stale_run", "对局已重置")
        player = self.players.get(player_id)
        if not player:
            raise FixtureError("unknown_player", "请先选择角色")
        if player["ready"]:
            return []
        if self.phase != "waiting" or self.paused:
            raise FixtureError("wrong_phase", "当前无法准备")
        player["ready"] = True
        items = [("player_ready", {"player_id": player_id})]
        if len(self.players) == 2 and all(p["ready"] for p in self.players.values()):
            self.phase = "main"
            items.append(("phase_change", {"before": "waiting", "after": "main"}))
        return self._record(*items)

    def current_choice(self, player_id):
        node = self._node()
        if not node or player_id not in self.players:
            return None
        previous = self.choices.get((player_id, node))
        return {"run_id": self.run_id, "revision": self.revision, "phase": self.phase, "node_id": node,
                "prompt": "技术接线测试，请选择一项。", "options": deepcopy(OPTIONS),
                "submitted": previous is not None,
                "selected_option_id": previous["option_id"] if previous else None,
                "waiting_for_players": self._pending_players()}

    def submit_choice(self, submission):
        player = self.players.get(submission["player_id"])
        node = self._node()
        if not player:
            raise FixtureError("unknown_player", "没有该玩家的选择权限")
        if not node or self.paused or node != submission["node_id"]:
            raise FixtureError("wrong_phase", "该节点目前无法提交")
        key = (player["player_id"], node)
        if key in self.choices:
            raise FixtureError("choice_already_submitted", "本轮已经选择")
        by_option = {option["option_id"]: index for index, option in enumerate(OPTIONS)}
        option_index = by_option.get(submission["option_id"])
        if option_index is None:
            raise FixtureError("invalid_option", "没有这个选项")
        char_id = player["char_id"]
        before = self.traits[char_id].copy()
        trait = SCHEMA[self.round]["key"]
        delta = (0.05, -0.05, 0.1, -0.1)[option_index]
        self.traits[char_id][trait] = round(min(1, max(0, before[trait] + delta)), 2)
        self.tick += 1
        record = {**submission, "char_id": char_id, "choice_id": f"{node}-{char_id}", "tick": self.tick}
        change = {"choice_id": record["choice_id"], "node_id": node, "char_id": char_id, "before": before,
                  "requested_delta": {trait: delta}, "after": self.traits[char_id].copy(), "tick": self.tick}
        self.choices[key] = {**record, "change": change}
        items = [("player_choice", record), ("trait_change", change)]
        if not self._pending_players():
            self.round += 1
            if self.round == len(NODES):
                self.branch_traits = deepcopy(self.traits)
                self.phase = "branch"
                items.append(("phase_change", {"before": "main", "after": "branch", "node_id": node,
                                               "choice_id": record["choice_id"]}))
                items.extend(("handoff", {"char_id": p["char_id"], "before": p["player_id"], "after": "ai",
                                          "reason": "phase_transition"}) for p in self.players.values())
        return self._record(*items)

    def set_paused(self, paused):
        if self.paused == paused:
            return []
        self.paused = paused
        self.decision_pending = None
        self.prepared_context = None
        return self._record(("control", {"operation": "pause" if paused else "resume"}))

    def set_mode(self, mode):
        if self.mode == mode:
            return []
        self.mode = mode
        self.decision_pending = None
        self.prepared_context = None
        return self._record(("control", {"operation": "mode", "mode": mode}))

    def prepare_step(self, manual=False):
        if not self.technical_branch or self.phase != "branch" or self.paused != manual or self.decision_pending:
            return None
        char_id, name, location = CHARACTERS[self.decision_count % len(CHARACTERS)]
        decision_id = f"fixture-decision-{self.decision_count + 1}-{self.revision}"
        self.decision_pending = {"decision_id": decision_id, "char_id": char_id, "manual": manual,
                                 "status": "pending"}
        context = {"run_id": self.run_id, "revision": self.revision, "decision_id": decision_id, "manual": manual,
                   "phase": "branch", "character": {"char_id": char_id, "name": name, "role": name,
                                                    "location": location, "traits": self.traits[char_id].copy()},
                   "beliefs": [], "judgments": [], "recent_experiences": [], "known_relations": {},
                   "allowed_actions": [
                       {"option_id": "wait", "type": "wait", "target": None, "place": None,
                        "source_belief": None, "description": "原地等待"},
                       {"option_id": "look", "type": "observe", "target": None, "place": location,
                        "source_belief": None, "description": "观察所在地点"},
                   ]}
        self.prepared_context = deepcopy(context)
        return context

    def commit_fallback(self, context, proposal, reason, elapsed_ms):
        return self.commit_decision(context, proposal, "rules", fallback={"reason": reason, "elapsed_ms": elapsed_ms})

    def commit_decision(self, context, proposal, source, fallback=None):
        if context != self.prepared_context or not self.decision_pending:
            raise FixtureError("stale_decision", "决策已经过期")
        options = {item["option_id"]: item for item in context["allowed_actions"]}
        selected = options.get(proposal["selected_option_id"])
        if not selected or proposal.get("basis") or not set(proposal.get("trait_keys", [])) <= set(context["character"]["traits"]):
            raise FixtureError("invalid_proposal", "提议超出技术测试候选或依据")
        if fallback:
            self.mode = "rules"
        self.decision_count += 1
        self.tick += 1
        self.decision_pending = None
        self.prepared_context = None
        decision_id = context["decision_id"]
        char_id = context["character"]["char_id"]
        action_id = f"fixture-action-{self.decision_count}"
        decision = {"decision_id": decision_id, "char_id": char_id, "attempt": 2 if fallback else 1,
                    "decision_source": source, "explanation_source": "llm" if source == "llm" else "template",
                    "validation_status": "accepted", "rejection_reason": None, "proposal": deepcopy(proposal),
                    "traits_used": context["character"]["traits"], "belief_ids_used": [],
                    "executed_action_id": action_id}
        action = {"action_id": action_id, "char_id": char_id, "decision_id": decision_id,
                  "decision_source": source, "status": "executed", "type": selected["type"],
                  "result": "技术测试动作已执行"}
        self.latest[char_id] = decision
        self.actions[char_id] = action
        items = []
        if fallback:
            items.extend([("llm_fallback", {**fallback, "decision_id": decision_id, "attempt": 1}),
                          ("decision", {"decision_id": decision_id, "char_id": char_id, "attempt": 1,
                                        "decision_source": "llm", "validation_status": "rejected",
                                        "rejection_reason": fallback["reason"], "executed_action_id": None})])
        items.extend([("decision", decision), ("action", action)])
        if self.decision_count >= 5:
            self.phase = "finished"
            items.append(("phase_change", {"before": "branch", "after": "finished"}))
        return self._record(*items)

    def lens_character(self, char_id):
        row = next((row for row in CHARACTERS if row[0] == char_id), None)
        if row is None:
            raise FixtureError("unknown_character", "找不到角色")
        character = self._character(*row)
        character.update(base_traits={item["key"]: 0.5 for item in SCHEMA}, traits=self.traits[char_id],
                         branch_start_traits=self.branch_traits[char_id] if self.branch_traits else None)
        records = [item for item in self.choices.values() if item["char_id"] == char_id]
        return deepcopy({"run_id": self.run_id, "phase": self.phase, "char": character,
                         "trait_changes": [item["change"] for item in records],
                         "own_choices": [{key: row[key] for key in ("choice_id", "node_id", "option_id", "tick")}
                                         for row in records],
                         "beliefs": [], "judgments": [], "latest_decision": self.latest.get(char_id),
                         "next_action": self.actions.get(char_id), "recent_changes": []})

    def lens_chain(self, fact_id):
        raise FixtureError("unknown_fact", "技术接线数据没有传播链")

    def log(self, since_seq=0):
        return deepcopy(self.events[since_seq:])


def rule_decide(context):
    option_id = "look" if context["character"]["traits"]["A"] > 0.5 else "wait"
    return {"selected_option_id": option_id, "judgments": [], "basis": [], "trait_keys": ["A"],
            "explanation": "按技术测试角色的当前性格选择候选动作。"}
