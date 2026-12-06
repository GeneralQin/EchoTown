from dataclasses import dataclass
from importlib import import_module, util
import json
import os
from pathlib import Path
from typing import Callable

from .fixture import FixtureEngine, rule_decide as fixture_rule_decide


ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "content"
# A validates a branch object even for a main-only room. The port never schedules this branch.
DISABLED_BRANCH = {"facts": [], "observations": [], "allowed_action_types": ["wait"], "max_decisions": 1}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class EnginePort:
    engine: object
    rule_decide: Callable[[dict], dict]
    scenario: dict
    data_source: str
    integration_status: str
    branch_source: str

    @property
    def player_character_ids(self):
        return self.scenario.get("player_character_ids", [])

    def snapshot(self):
        state = self.engine.snapshot()
        return {
            **state,
            "data_source": self.data_source,
            "integration_status": self.integration_status,
            "player_character_ids": self.player_character_ids,
            "trait_schema": self.scenario.get("trait_schema", []),
            "trait_config_status": "confirmed" if self.data_source == "server" else "pending",
            "branch_source": self.branch_source,
            "branch_ready": self.branch_source != "pending" and state.get("branch_ready", True) is True,
        }

    def current_choice(self, player_id):
        choice = self.engine.current_choice(player_id)
        if choice is None:
            return None
        if choice.get("submitted") and choice.get("selected_option_id") is None:
            player = next((row for row in self.engine.snapshot()["players"] if row["player_id"] == player_id), None)
            if player:
                lens = self.engine.lens_character(player["char_id"])
                selected = next((item.get("option_id") for item in lens.get("own_choices", [])
                                 if item.get("node_id") == choice["node_id"]), None)
                choice = {**choice, "selected_option_id": selected}
        nodes = self.scenario.get("main", {}).get("nodes", [])
        if isinstance(nodes, dict):
            nodes = list(nodes.values())
        for index, node in enumerate(nodes, start=1):
            if node["node_id"] == choice["node_id"]:
                return {
                    "round_index": index,
                    "round_total": len(nodes),
                    "title": node.get("title", f"第 {index} 轮"),
                    **choice,
                }
        return choice


def fixture_port(technical_branch=False, reason="fixture"):
    engine = FixtureEngine(technical_branch=technical_branch)
    return EnginePort(engine, fixture_rule_decide, engine.scenario, "fixture", reason,
                      "fixture" if technical_branch else "pending")


def read_config(name):
    return json.loads((CONTENT / name).read_text(encoding="utf-8-sig"))


def load_engine(*, branch_demo=None):
    if branch_demo is None:
        branch_demo = os.environ.get("ECHO_BRANCH_DEMO") == "1"
    if util.find_spec("engine") is None:
        return fixture_port(reason="awaiting_engine")
    if branch_demo:
        scenario = read_config("scenario.integration.json")
        branch_source = "fixture"
    elif (CONTENT / "scenario.json").is_file():
        scenario = read_config("scenario.json")
        if scenario.get("is_fixture") or scenario.get("fixture") or scenario.get("data_source") == "fixture":
            raise ValueError("Use ECHO_BRANCH_DEMO=1 to load a branch fixture.")
        branch_source = "server"
    elif (CONTENT / "mainline.json").is_file():
        compose = import_module("engine.content").compose_scenario
        scenario = compose(read_config("mainline.json"), DISABLED_BRANCH,
                           scenario_id="echotown_mainline")
        branch_source = "pending"
    else:
        return fixture_port(reason="awaiting_scenario")
    module = import_module("engine.engine")
    # The session already owns the JSONL writer and WebSocket event cursor.
    engine = module.Engine(scenario, seed=7, mode="rules", log_dir=None)
    return EnginePort(engine, module.rule_decide, engine.scenario, "server", "engine_connected", branch_source)
