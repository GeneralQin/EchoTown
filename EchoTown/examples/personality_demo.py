"""Run an isolated personality comparison using the real mainline and fixture branch."""
from pathlib import Path
import json

from engine import Engine, rule_decide
from engine.content import compose_scenario
from engine.decide import rule_scores


ROOT = Path(__file__).resolve().parent.parent
RUMOR = "钟楼管理员的辞职申请提交日期记载为三天前"


def scenario_fixture(profile=None):
    mainline = json.loads((ROOT / "content/mainline.json").read_text(encoding="utf-8"))
    branch = json.loads((ROOT / "content/branch.personality.fixture.json").read_text(encoding="utf-8"))
    if profile is not None:
        # Synthetic starting values chosen so five A choices reach the controlled profile.
        teacher = next(c for c in mainline["characters"] if c["char_id"] == "teacher")
        deltas = [node["options_by_player"]["teacher"][0]["trait_delta"] for node in mainline["main"]["nodes"]]
        teacher["base_traits"] = {key: value - sum(delta.get(key, 0) for delta in deltas)
                                  for key, value in profile.items()}
    result = compose_scenario(mainline, branch, scenario_id="personality_comparison_fixture")
    result.update(is_fixture=True, fixture_scope="教师性格对照，新增档案登记仅用于测试",
                  known_relations={"teacher": {"resident": 0.75, "mayor": 0.8}})
    for character in result["characters"]:
        if character["char_id"] in ("guard", "doctor"):
            character["location"] = "guard_post" if character["char_id"] == "guard" else "clinic"
    return result


def fixed_proposal(context, action):
    return {"selected_option_id": action["option_id"], "judgments": [],
            "basis": action.get("required_belief_ids", [action["source_belief"]] if action["source_belief"] else []),
            "trait_keys": [], "explanation": "对照实验固定前置行动"}


def prepare_teacher(scenario, selections="AAAAA", mode="rules"):
    engine = Engine(scenario, 7, mode, log_dir=None)
    for player, character in (("r", "resident"), ("t", "teacher")):
        engine.join_player(player, character)
        engine.ready_player(player, engine.run_id)
    for index, choice in enumerate(selections):
        for player in ("r", "t"):
            current = engine.current_choice(player)
            engine.submit_choice({"run_id": engine.run_id, "request_id": f"{player}-{index}",
                                  "player_id": player, "node_id": current["node_id"],
                                  "option_id": choice if player == "t" else "A",
                                  "expected_revision": current["revision"]})
    source = "rules" if mode == "rules" else "llm"
    while True:
        context = engine.prepare_step()
        actor = context["character"]["char_id"]
        if actor == "teacher":
            return engine, context
        if actor == "resident":
            belief = next(b for b in context["beliefs"] if b["claim"]["object"] == RUMOR)
            action = next(a for a in context["allowed_actions"]
                          if a["target"] == "teacher" and a["source_belief"] == belief["belief_id"])
        else:
            action = next(a for a in context["allowed_actions"] if a["type"] == "wait")
        engine.commit_decision(context, fixed_proposal(context, action), source)


def comparison():
    neutral = dict.fromkeys("ARTDCE", 0.5)
    for name, d, r in (("教师甲", 0.75, 0.45), ("教师乙", 0.45, 0.75)):
        engine, context = prepare_teacher(scenario_fixture({**neutral, "D": d, "R": r}))
        proposal = rule_decide(context)
        events = engine.commit_decision(context, proposal, "rules")
        yield {"profile": name, "context": context,
               "decision": engine.lens_character("teacher")["latest_decision"],
               "scores": rule_scores(context),
               "executed_action": next(event["payload"] for event in events if event["type"] == "action")}


if __name__ == "__main__":
    for row in comparison():
        print(json.dumps(row, ensure_ascii=False, indent=2))
