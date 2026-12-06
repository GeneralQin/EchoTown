"""Phase helpers. Scenario player references use playable character ids.

Runtime player ids are not known while authoring a scenario; Engine resolves them
through the joined slots. This convention is explicit in the handoff README.
"""


def pending_players(node: dict, players: dict, choices: list) -> list[str]:
    chosen = {record["player_id"] for record in choices if record["node_id"] == node["node_id"]}
    return [pid for pid, player in players.items()
            if player["char_id"] in node["required_players"] and pid not in chosen]


def all_ready(players: dict, required: int) -> bool:
    return len(players) == required and all(player["ready"] for player in players.values())
