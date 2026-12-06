"""TECHNICAL FIXTURE ONLY. Names, traits and events are not approved content."""
from copy import deepcopy


def technical_fixture() -> dict:
    traits = [
        {"key": "fixture_care", "name": "测试谨慎参数", "description": "仅测试配置化属性，不代表正式人格维度"},
        {"key": "fixture_energy", "name": "测试活跃参数", "description": "仅测试属性变化与决策上下文"},
    ]
    characters = [{"char_id": f"c{i}", "name": f"技术角色{i}", "role": "fixture",
                   "persona_zh": "仅用于接口测试的占位角色", "tags": ["fixture"],
                   "base_traits": {"fixture_care": .4, "fixture_energy": .5}, "location": "lab"}
                  for i in range(1, 6)]
    claim = {"actor": "c5", "act": "fixture_transfer", "object": "fixture_item", "place": "lab",
             "time": 0, "intent": "fixture_authorized", "certainty": "seen", "intensity": 0, "tone": "neutral"}
    return {
        "scenario_id": "technical_fixture_v1", "title": "技术 fixture，非正式剧情", "is_fixture": True,
        "required_players": 2, "trait_schema": traits, "characters": characters,
        "player_character_ids": ["c1", "c2"], "locations": ["lab", "annex"],
        "main": {"start_node_id": "node_1", "nodes": [
            {"node_id": "node_1", "prompt": "技术 fixture：选择一种处理方式",
             "required_players": ["c1", "c2"], "options_by_player": {
                 cid: [{"option_id": "careful", "label": "测试选项：增加谨慎参数", "trait_delta": {"fixture_care": .4}},
                       {"option_id": "quick", "label": "测试选项：降低谨慎参数", "trait_delta": {"fixture_care": -.3}}]
                 for cid in ("c1", "c2")}, "next_node_id": None}]},
        "branch": {
            "facts": [{"fact_id": "fixture_fact", "tick": 0, "claim": claim}],
            "observations": [{"holder": "c1", "fact_id": "fixture_fact",
                              "slots": ["actor", "act", "object", "place", "time"],
                              "certainty": "guess", "confidence": .6}],
            "evidence": [{"evidence_id": "fixture_receipt", "holder": "c2", "fact_id": "fixture_fact",
                          "slots": list(claim), "place": "lab", "available_tick": 7, "known": True,
                          "confidence": .95, "description": "核实本角色可接触的测试凭证"}],
            "allowed_action_types": ["wait", "share", "verify", "move", "act"],
            "actions": [
                {"option_id": "fixture_alert", "type": "act", "actor": "c3", "place": "lab",
                 "description": "根据已有负面判断触发测试操作", "requires_belief": {"slot": "tone", "equals": "negative"},
                 "effect": {"resource": "fixture_alerts", "delta": 1}},
                {"option_id": "fixture_resolve", "type": "act", "actor": "c3", "place": "lab",
                 "description": "根据已有授权信息触发测试修正操作",
                 "requires_belief": {"slot": "intent", "equals": "fixture_authorized"},
                 "effect": {"resource": "fixture_resolved", "delta": 1}},
            ],
            "resources": {"fixture_alerts": 0, "fixture_resolved": 0},
            "end_condition": None, "max_decisions": 20,
        },
        "known_relations": {f"c{i}": {f"c{j}": .8 for j in range(1, 6) if j != i} for i in range(1, 6)},
        "memory_transfer": {"own_choices": True, "own_observations": True},
        "distortion_params": {"ops": {
            "omit": {"base": .15}, "drop_hedge": {"base": .4},
            "infer": {"base": .4}, "exaggerate": {"base": .2}, "taint": {"base": .3},
        }, "infer_values": {"intent": ["fixture_suspected"]}},
        "dialog_templates": {},
    }


def start_branch(engine, choice: str = "careful"):
    for index, cid in enumerate(engine.scenario["player_character_ids"], 1):
        pid = f"p{index}"
        engine.join_player(pid, cid)
        engine.ready_player(pid, engine.run_id)
    while engine.phase == "main":
        for pid in engine.snapshot()["pending_players"]:
            current = engine.current_choice(pid)
            options = [o["option_id"] for o in current["options"]]
            engine.submit_choice({"run_id": engine.run_id, "request_id": f"{pid}:{current['node_id']}",
                                  "player_id": pid, "node_id": current["node_id"],
                                  "option_id": choice if choice in options else options[0],
                                  "expected_revision": engine.revision})
    return engine
