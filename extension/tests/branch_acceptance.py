"""Exercise the Windows integration over loopback HTTP and two WebSockets.

Run from the package root with its bundled Python, or a Python with
EchoTown/server/requirements.txt installed:

    EchoTown/runtime/python.exe -B -X utf8 extension/tests/branch_acceptance.py
    EchoTown/runtime/python.exe -B -X utf8 extension/tests/branch_acceptance.py --output-dir PATH

The optional output contains unmodified response bodies from the branch GET API.
"""

import argparse
import asyncio
from collections import Counter, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn
from websockets.asyncio.client import connect


EXTENSION = Path(__file__).resolve().parents[1]
GAME = EXTENSION.parent / "EchoTown"
ROLES = ("resident", "teacher")
TRAITS = set("ARTDCE")
RELAY_ROLES = {"review": ("resident", "teacher"), "seal": ("teacher", "resident"),
               "family": ("resident", "teacher")}
NAMES = {"resident": "居民", "teacher": "教师"}
SEEDS = range(1, 19)


@dataclass
class AcceptedBranch:
    seed: int
    path: str
    run: str
    traits: dict
    review: dict


async def request(origin, path, data=None, expected=200):
    def send():
        payload = json.dumps(data).encode("utf-8") if data is not None else None
        req = Request(origin + path, data=payload, headers={"Content-Type": "application/json"})
        try:
            response = build_opener(ProxyHandler({})).open(req, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            body = json.loads(raw)
            assert response.status == expected, (path, response.status, body)
            return body, raw

    return await asyncio.to_thread(send)


async def body(origin, path, data=None, expected=200):
    result, _ = await request(origin, path, data, expected)
    return result


@asynccontextmanager
async def serve(app, listener):
    service = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="websockets", access_log=False))
    task = asyncio.create_task(service.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(5):
            while not service.started:
                if task.done():
                    task.result()
                    raise RuntimeError("Loopback service stopped during startup")
                await asyncio.sleep(0.02)
        yield
    finally:
        service.should_exit = True
        await task


@asynccontextmanager
async def running_package(run_dir):
    # This is a local test process. Disable provider requests even if launched
    # from a terminal configured for the live game.
    os.environ["ECHO_LLM_KEY"] = ""
    sys.path[:0] = [str(GAME), str(EXTENSION), str(EXTENSION / "backend")]

    import branch_service
    import launch
    import server.app as main_service

    stage_lines = branch_service.stage_lines
    pending_seeds = deque()
    controlled = {}

    def seeded_stage_lines(stage_id, run_seed, **options):
        if run_seed not in controlled and pending_seeds:
            controlled[run_seed] = pending_seeds.popleft()
        return stage_lines(stage_id, controlled.get(run_seed, run_seed), **options)

    create_main_app = main_service.create_app

    def create_main_app_with_temp_saves(*args, **options):
        options["run_dir"] = run_dir
        return create_main_app(*args, **options)

    with launch.listen("127.0.0.1", 0) as main_listener, launch.listen("127.0.0.1", 0) as branch_listener:
        address = f"127.0.0.1:{main_listener.getsockname()[1]}"
        origin = f"http://{address}"
        os.environ["ECHO_HOST_URL"] = origin
        with patch.object(main_service, "create_app", create_main_app_with_temp_saves):
            main = launch.build_app(branch_listener.getsockname()[1])
        branch = branch_service.create_app()
        with patch.object(branch_service, "stage_lines", seeded_stage_lines):
            async with serve(branch, branch_listener), serve(main, main_listener):
                yield origin, f"ws://{address}/ws", pending_seeds, controlled


async def socket_snapshot(client, run_id, phase):
    async with asyncio.timeout(5):
        while True:
            frame = json.loads(await client.recv())
            if frame["type"] == "snapshot":
                state = frame["data"]
                if state["run_id"] == run_id and state["phase"] == phase:
                    return state


async def play_main(origin, sockets, option_id, *, reset):
    if reset:
        state = await body(origin, "/api/world/reset", {"seed": 7})
    else:
        state = await body(origin, "/api/world/state")
    assert state["data_source"] == "server" and state["phase"] == "waiting", state
    run = state["run_id"]
    players = {role: f"acceptance-{role}" for role in ROLES}
    for role, player_id in players.items():
        await body(origin, "/api/player/join", {"player_id": player_id, "char_id": role})
    assert (await body(origin, "/api/player/ready", {"run_id": run, "player_id": players["resident"]}))[
        "phase"] == "waiting"
    state = await body(origin, "/api/player/ready", {"run_id": run, "player_id": players["teacher"]})
    assert state["phase"] == "main"
    await asyncio.gather(*(socket_snapshot(client, run, "main") for client in sockets))

    for round_index in range(1, 6):
        node_id = state["main_node_id"]
        for role, player_id in players.items():
            choice = await body(origin, f"/api/player/choice?player_id={player_id}")
            assert choice["round_index"] == round_index and choice["round_total"] == 5, choice
            assert not choice["submitted"] and choice["node_id"] == node_id, choice
            assert option_id in {option["option_id"] for option in choice["options"]}, choice
            state = await body(origin, "/api/player/choice", {
                "run_id": run, "player_id": player_id, "expected_revision": state["revision"],
                "node_id": node_id, "option_id": option_id, "request_id": f"{round_index}-{role}",
            })
            if role == "resident":
                assert state["main_node_id"] == node_id and state["pending_players"] == [players["teacher"]], state

    assert state["phase"] == "branch" and all(char["controller"] == "ai" for char in state["characters"]), state
    snapshots = await asyncio.gather(*(socket_snapshot(client, run, "branch") for client in sockets))
    assert snapshots[0] == snapshots[1] == state
    starting_traits = {}
    for role in ROLES:
        lens = await body(origin, f"/api/lens/character/{role}")
        assert len(lens["own_choices"]) == 5 and {row["option_id"] for row in lens["own_choices"]} == {option_id}
        char = lens["char"]
        assert char["branch_start_traits"] == char["traits"] != char["base_traits"]
        starting_traits[role] = char["branch_start_traits"]
    log = await body(origin, f"/api/log?run_id={run}")
    assert sum(event["type"] == "player_choice" for event in log) == 10
    assert sum(event["type"] == "handoff" for event in log) == 2
    return run, starting_traits


def indexes(view):
    feed = {event["id"]: event for event in view["feed"]}
    lines = {line["id"]: line for line in view["lines"]}
    assert len(feed) == len(view["feed"]) and len(lines) == len(view["lines"])
    assert set(lines) <= set(feed)
    return feed, lines


def relays(view):
    feed, lines = indexes(view)
    sampled = {}
    for line in lines.values():
        hop = line["transmission"]
        if hop and hop["outcome"] == "quote":
            assert hop["original"] == hop["retelling"] == lines[hop["source_line_id"]]["text"]
            assert hop["sender"] == line["speaker"] and hop["receiver"]
            assert hop["selection"]["probabilities"] == {"quote": 1.0}
            assert hop["selection"]["roll"] is None and hop["inputs"] is None
        if hop is None or "personality" not in (hop["inputs"] or {}):
            continue
        stage_id = line["stage_id"]
        assert stage_id not in sampled
        sampled[stage_id] = hop
        source = lines[hop["source_line_id"]]
        sender, receiver = RELAY_ROLES[stage_id]
        assert (hop["sender_role"], hop["receiver_role"]) == (sender, receiver), hop
        assert hop["sender"] == line["speaker"] == NAMES[sender]
        assert hop["source"] == source["speaker"]
        assert source["transmission"]["receiver_role"] == sender
        assert hop["receiver"] == NAMES[receiver]
        assert source["stage_id"] == stage_id and source["text"] == hop["original"]
        assert source["transmission"]["after_claim"] == hop["before_claim"]
        assert line["text"] == feed[line["id"]]["text"] == hop["retelling"]

        personality = hop["inputs"]["personality"]
        values = personality["trait_values"]
        weights = personality["trait_weights"]
        raw_traits = personality["raw_traits"]
        scale = personality["scale"]
        assert set(values) == set(raw_traits) == TRAITS
        assert values == {key: max(0.0, min(1.0, value / scale)) for key, value in raw_traits.items()}
        contributions = personality["contributions"]
        assert set(weights) == set(contributions) <= TRAITS and weights
        for trait, weight in weights.items():
            assert math.isclose(contributions[trait], (values[trait] - 0.5) * weight, abs_tol=1e-12)
        assert math.isclose(personality["multiplier"], max(0, 1 + sum(contributions.values())), abs_tol=1e-12)

        draw = hop["selection"]
        probabilities = draw["probabilities"]
        assert draw == hop["inputs"]["type_draw"]
        assert draw["draw_kind"] == "cumulative_probability"
        assert set(draw["candidates"]) == set(probabilities)
        assert math.isclose(sum(probabilities.values()), 1) and all(0 <= p <= 1 for p in probabilities.values())
        assert 0 <= draw["roll"] < 1
        base_chances = draw["base_chances"]
        keep = math.prod(1 - p for p in base_chances.values())
        assert math.isclose(keep, probabilities["preserve"])
        weighted = {kind: p * draw["type_weights"][kind] for kind, p in base_chances.items() if p > 0}
        total = sum(weighted.values())
        for kind, weight in weighted.items():
            assert math.isclose(probabilities[kind], (1 - keep) * weight / total, abs_tol=1e-12)

        cutoff = 0.0
        selected = "preserve"
        for result in draw["candidates"]:
            cutoff += probabilities[result]
            if draw["roll"] < cutoff:
                selected = result
                break
        assert selected == draw["selected"] == hop["outcome"], draw
        applied = [op["op"] for op in hop["operations"] if op["applied"]]
        if selected == "preserve":
            assert not applied and hop["original"] == hop["retelling"] and not hop["diffs"], hop
            assert hop["before_claim"] == hop["after_claim"]
        else:
            assert applied == [selected] and hop["original"] != hop["retelling"] and hop["diffs"], hop
            assert line["evidence"] and feed[line["id"]]["evidence"], line
    return sampled


def check_same_game(views):
    resident, teacher = views
    assert [view["role"] for view in views] == list(ROLES)
    for key in ("id", "host_run", "revision", "stage", "finished", "mode", "lines", "outcome", "seal"):
        assert resident[key] == teacher[key], key
    all_feed = [[row for row in view["feed"] if row["kind"] != "thought"] for view in views]
    assert all_feed[0] == all_feed[1]
    assert [view["lens"]["name"] for view in views] == [NAMES[role] for role in ROLES]


async def enter_branch(origin, run, starting_traits, option_id):
    create = "/api/branch/sessions"
    # Press both seats' entry action concurrently, including a repeated request
    # from one seat. Require a single Game per finished original mainline.
    views = await asyncio.gather(*(body(origin, create, {"role": role, "host_run": run})
                                   for role in (*ROLES, "resident")))
    assert views[0] == views[2]
    check_same_game(views[:2])
    path = f'{create}/{views[0]["id"]}'
    assert views[0]["revision"] == 0 and views[0]["host_run"] == run
    assert views[0]["experience"] == "host"

    for role, view in zip(ROLES, views):
        assert view["lens"]["traits"] == starting_traits[role]
        own_choices = view["own_choices"]
        assert len(own_choices) == 5 and {row["option_id"] for row in own_choices} == {option_id}
        assert view["decisions"] == []
    review = relays(views[0])["review"]
    assert review["inputs"]["personality"]["trait_values"] == starting_traits["resident"]
    return path, review


def check_decisions(view, starting_traits, sampled):
    feed, _ = indexes(view)
    thought_ids = {event["id"] for event in feed.values() if event["kind"] == "thought"}
    role = view["role"]
    expected_stages = [stage for stage, (actor, _) in RELAY_ROLES.items() if actor == role]
    assert [decision["stage_id"] for decision in view["decisions"]] == expected_stages
    assert thought_ids == {decision["thought_id"] for decision in view["decisions"]}
    assert view["last_decision"] == view["decisions"][-1]

    for index, decision in enumerate(view["decisions"]):
        assert decision["role"] == role and decision["source"] == decision["mode"] == "rules"
        assert decision["explanation"] and decision["choice"]
        line = feed[decision["line_id"]]
        assert line["text"].find(decision["choice"]) >= 0 and line["stage_id"] == decision["stage_id"]
        thought = feed[decision["thought_id"]]
        assert thought["text"] == decision["explanation"] and thought["speaker"] == NAMES[role]

        audit = decision["audit"]
        traits = audit["trait_values"]
        assert set(traits) == set(audit["trait_snapshot"]) == TRAITS and set(audit["trait_keys"]) <= TRAITS
        assert all(math.isclose(traits[name], audit["trait_snapshot"][name] / audit["trait_scale"]) for name in TRAITS)
        if index == 0:
            assert audit["trait_snapshot"] == starting_traits[role]
        assert traits == sampled[decision["stage_id"]]["inputs"]["personality"]["trait_values"]

        evidence = audit["evidence"]
        assert evidence and not audit["basis_ids"] and not decision["basis"]
        known = {record["belief_id"]: record for record in view["lens"]["belief_records"]}
        for record in evidence:
            assert record["text"] in view["lens"]["beliefs"] and record["usage"] == "context", record
            assert {**record, "usage": "known"} == known[record["belief_id"]]
            assert feed[record["line_id"]]["seq"] < line["seq"], record

        candidates = audit["candidates"]
        assert len(candidates) > 1 and [candidate["action_id"] for candidate in candidates] == audit["candidate_ids"]
        assert audit["rule_scores"] == {candidate["action_id"]: candidate["score"] for candidate in candidates}
        for candidate in candidates:
            assert set(candidate["trait_weights"]) == set(candidate["trait_contributions"]) == TRAITS
            for key, contribution in candidate["trait_contributions"].items():
                expected = (traits[key] - 0.5) * candidate["trait_weights"][key]
                assert math.isclose(contribution, expected, abs_tol=1e-6), candidate
            assert math.isclose(candidate["score"], sum(candidate["trait_contributions"].values()), abs_tol=1e-6)
        winner = max(candidates, key=lambda candidate: candidate["score"])
        assert decision["action_id"] == winner["action_id"] and decision["choice"] == winner["label"]


async def completed_views(origin, path, starting_traits, run):
    async with asyncio.timeout(20):
        while not (await body(origin, f"{path}?role=resident"))["finished"]:
            await asyncio.sleep(0.1)

    # A browser-side role switch and refresh are each another GET on the same
    # resource. A repeated POST models opening the already-registered run again.
    results = [await request(origin, f"{path}?role={role}") for role in ROLES]
    views = [view for view, _ in results]
    check_same_game(views)
    assert views[0]["finished"] and views[0]["revision"] == 3
    sampled = relays(views[0])
    assert set(sampled) == set(RELAY_ROLES)
    for role, (view, raw) in zip(ROLES, results):
        check_decisions(view, starting_traits, sampled)
        assert await request(origin, f"{path}?role={role}") == (view, raw)
        assert await body(origin, "/api/branch/sessions", {"role": role, "host_run": run}) == view
    return results, Counter(hop["outcome"] for hop in sampled.values())


async def check(origin, socket_origin, pending_seeds, controlled):
    health = await body(origin, "/api/branch/health")
    assert health["host_configured"] and health["ab"] == "disabled"
    branches = []
    counts = Counter()
    async with connect(f"{socket_origin}?player_id=acceptance-resident", proxy=None) as resident, \
               connect(f"{socket_origin}?player_id=acceptance-teacher", proxy=None) as teacher:
        sockets = (resident, teacher)
        waiting = await body(origin, "/api/world/state")
        await asyncio.gather(*(socket_snapshot(client, waiting["run_id"], "waiting") for client in sockets))
        await body(origin, "/api/branch/sessions", {"role": "resident", "host_run": waiting["run_id"]}, expected=409)

        runs = [(SEEDS[0], "A"), (SEEDS[0], "B"), *((seed, "A") for seed in SEEDS[1:])]
        for index, (seed, option) in enumerate(runs):
            run, starting_traits = await play_main(origin, sockets, option, reset=index != 0)
            pending_seeds.append(seed)
            path, first_relay = await enter_branch(origin, run, starting_traits, option)
            assert not pending_seeds and len(controlled) == index + 1
            branches.append(AcceptedBranch(seed, path, run, starting_traits, first_relay))
            if option == "A":
                counts[first_relay["outcome"]] += 1

    paired_a, paired_b = branches[:2]
    relay_a, relay_b = paired_a.review, paired_b.review
    assert paired_a.path != paired_b.path and paired_a.run != paired_b.run
    assert relay_a["before_claim"] == relay_b["before_claim"] and relay_a["original"] == relay_b["original"]
    assert relay_a["sender_role"] == relay_b["sender_role"] and relay_a["receiver_role"] == relay_b["receiver_role"]
    assert relay_a["selection"]["roll"] == relay_b["selection"]["roll"]
    personality_a = relay_a["inputs"]["personality"]
    assert personality_a["trait_values"] != relay_b["inputs"]["personality"]["trait_values"]
    assert relay_a["selection"]["probabilities"] != relay_b["selection"]["probabilities"]
    for sample in branches[2:]:
        assert sample.traits == paired_a.traits and sample.review["inputs"]["personality"] == personality_a
    assert counts["preserve"] > 0 and len(counts) >= 3, counts

    # Finish the same-seed pair and inspect additional runs if needed for a
    # single full response with both an unchanged and a changed sampled relay.
    results_a, outcomes_a = await completed_views(origin, paired_a.path, paired_a.traits, paired_a.run)
    results_b, outcomes_b = await completed_views(origin, paired_b.path, paired_b.traits, paired_b.run)
    if outcomes_a["preserve"] and len(outcomes_a) >= 2:
        selected_results, selected_seed, selected_outcomes = results_a, paired_a.seed, outcomes_a
    elif outcomes_b["preserve"] and len(outcomes_b) >= 2:
        selected_results, selected_seed, selected_outcomes = results_b, paired_b.seed, outcomes_b
    else:
        for branch in branches[2:]:
            result, outcomes = await completed_views(origin, branch.path, branch.traits, branch.run)
            if outcomes["preserve"] and len(outcomes) >= 2:
                selected_results, selected_seed, selected_outcomes = result, branch.seed, outcomes
                break
        else:
            raise AssertionError("No completed run showed both preserved and distorted sampled relays")

    print(f"PASS {len(branches)} original mainline runs, each with two WebSockets and five rounds")
    print(f"PASS {len(SEEDS)} distinct seeds with all-A traits: {dict(counts)}")
    print(f"PASS fixed seed {paired_a.seed}, source {relay_a['original']!r}, draw {relay_a['selection']['roll']:.12f}")
    for label, hop in [("all-A", relay_a), ("all-B", relay_b)]:
        print(f"  {label} traits={hop['inputs']['personality']['trait_values']}, "
              f"probabilities={hop['selection']['probabilities']}")
    print(f"PASS complete sample seed {selected_seed}: {dict(selected_outcomes)}, shared lines, "
          "role switch and refresh, three audited decisions")
    print("  choices all-A", [row["action_id"] for view, _ in results_a for row in view["decisions"]])
    print("  choices all-B", [row["action_id"] for view, _ in results_b for row in view["decisions"]])
    print(f"  sampled response session {selected_results[0][0]['id']} / original run {selected_results[0][0]['host_run']}")

    files = {"接口样例-居民.json": selected_results[0][1], "接口样例-教师.json": selected_results[1][1]}
    if selected_results is not results_a:
        files["接口样例-同种子全A居民.json"] = results_a[0][1]
    if selected_results is not results_b:
        files["接口样例-同种子全B居民.json"] = results_b[0][1]
    return files


async def main(output):
    with TemporaryDirectory(prefix="echotown-branch-acceptance-") as run_dir:
        async with running_package(Path(run_dir)) as (origin, socket_origin, pending_seeds, controlled):
            files = await check(origin, socket_origin, pending_seeds, controlled)
    if output is not None:
        output.mkdir(parents=True, exist_ok=True)
        for name, raw in files.items():
            path = output / name
            path.write_bytes(raw)
            print(f"SAVED {path.resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="Save the raw GET JSON example bodies")
    asyncio.run(main(parser.parse_args().output_dir))
