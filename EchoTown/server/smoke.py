"""Run C1 transport and scheduler checks on ephemeral loopback ports with technical fixtures."""

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn
from websockets.asyncio.client import connect

from .app import create_app
from .engine_port import fixture_port, load_engine
from .model import LLMUnavailable, local_context


async def http(base, path, data=None, expected=200):
    def send():
        body = json.dumps(data).encode() if data is not None else None
        request = Request(base + path, data=body, headers={"Content-Type": "application/json"})
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            result = json.load(response)
            assert response.code == expected, (path, response.code, result)
            return result

    return await asyncio.to_thread(send)


async def receive_snapshot(client, test):
    async with asyncio.timeout(5):
        while True:
            frame = json.loads(await client.recv())
            if frame["type"] == "snapshot" and test(frame["data"]):
                return frame["data"]


async def play_main(base, clients=(), pause_in_main=False):
    state = await http(base, "/api/world/state")
    run = state["run_id"]
    identities = {"p1": "resident", "p2": "teacher"}
    for player, role in identities.items():
        await http(base, "/api/player/join", {"player_id": player, "char_id": role})
    state = await http(base, "/api/player/ready", {"run_id": run, "player_id": "p1"})
    assert state["phase"] == "waiting"
    state = await http(base, "/api/player/ready", {"run_id": run, "player_id": "p2"})
    assert state["phase"] == "main"
    a_engine = state["data_source"] == "server"
    for client in clients:
        assert (await receive_snapshot(client, lambda value: value["phase"] == "main"))["run_id"] == run

    for number in range(1, 6):
        node = state["main_node_id"]
        p1 = {"run_id": run, "expected_revision": state["revision"], "player_id": "p1",
              "node_id": node, "option_id": "A" if a_engine else "a", "request_id": f"r{number}-p1"}
        p2 = {**p1, "player_id": "p2", "option_id": "B" if a_engine else "b", "request_id": f"r{number}-p2"}
        if pause_in_main and number == 1:
            paused = await http(base, "/api/world/pause", {})
            error = await http(base, "/api/player/choice", {**p1, "expected_revision": paused["revision"]}, 409)
            assert error["error"]["code"] == "wrong_phase"
            resumed = await http(base, "/api/world/resume", {})
            p1["expected_revision"] = resumed["revision"]
            p2["expected_revision"] = resumed["revision"]
        state = await http(base, "/api/player/choice", p1)
        assert state["main_node_id"] == node and state["pending_players"] == ["p2"]
        current = await http(base, "/api/player/choice?player_id=p1")
        assert current["round_index"] == number and current["round_total"] == 5
        assert current["submitted"] and current["selected_option_id"] == p1["option_id"]
        assert len(current["options"]) == 4
        assert await http(base, "/api/player/choice", p1) == state
        conflict = await http(base, "/api/player/choice", {**p1, "option_id": "d"}, 409)
        assert conflict["error"]["code"] == "request_conflict"
        stale = await http(base, "/api/player/choice", p2, 409)
        assert stale["error"]["code"] == "stale_revision"
        p2["expected_revision"] = state["revision"]
        state = await http(base, "/api/player/choice", p2)

    assert state["phase"] == "branch" and all(char["controller"] == "ai" for char in state["characters"])
    assert await http(base, "/api/player/choice", p2) == state
    for client in clients:
        assert (await receive_snapshot(client, lambda value: value["phase"] == "branch"))["run_id"] == run
    for char_id, expected_trait in [("resident", 0.55), ("teacher", 0.45)]:
        lens = await http(base, f"/api/lens/character/{char_id}")
        assert len(lens["trait_changes"]) == len(lens["own_choices"]) == 5
        if a_engine:
            assert lens["char"]["base_traits"] != lens["char"]["traits"]
            assert lens["char"]["branch_start_traits"] == lens["char"]["traits"]
        else:
            assert lens["char"]["base_traits"]["A"] == 0.5
            assert lens["char"]["branch_start_traits"]["A"] == expected_trait
    rows = await http(base, f"/api/log?run_id={run}&since=0")
    assert sum(row["type"] == "player_choice" for row in rows) == 10
    assert sum(row["type"] == "handoff" for row in rows) == 2
    return state


@asynccontextmanager
async def running_app(run_dir, technical_branch=False, gateway=None, port=None, **app_options):
    sock = socket.socket()
    with sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"127.0.0.1:{sock.getsockname()[1]}"
        app = create_app(port or fixture_port(technical_branch), gateway, run_dir, **app_options)
        config = uvicorn.Config(app, log_level="error", ws="websockets")
        service = uvicorn.Server(config)
        task = asyncio.create_task(service.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not service.started:
                    if task.done():
                        task.result()
                        raise RuntimeError("Smoke service did not start")
                    await asyncio.sleep(0.02)
            yield f"http://{origin}", f"ws://{origin}/ws"
        finally:
            service.should_exit = True
            await task


class StubGateway:
    configured = True

    def __init__(self):
        self.requests = asyncio.Queue()

    async def decide(self, context):
        if "run_id" not in context:
            return {}  # Independent preflight transport stub.
        response = asyncio.get_running_loop().create_future()
        await self.requests.put((context, response))
        try:
            return await asyncio.shield(response)
        except asyncio.CancelledError:
            return await response  # Simulate an external provider replying after cancellation.


async def check_disconnect(run_dir, port):
    grace = 0.4
    async with running_app(run_dir, port=port, disconnect_grace=grace) as (base, ws):
        resident_ws = ws + "?player_id=p1"
        teacher_ws = ws + "?player_id=p2"
        async with connect(ws) as audience, connect(teacher_ws) as teacher:
            await receive_snapshot(teacher, lambda state: state["phase"] == "waiting")
            async with connect(resident_ws) as first, connect(resident_ws) as second:
                await receive_snapshot(second, lambda state: state["phase"] == "waiting")
                await http(base, "/api/player/join", {"player_id": "p1", "char_id": "resident"})
                await http(base, "/api/player/join", {"player_id": "p2", "char_id": "teacher"})
                await first.close()
                await asyncio.sleep(grace + 0.15)
                assert len((await http(base, "/api/world/state"))["players"]) == 2
            lobby = await receive_snapshot(audience, lambda state: [p["player_id"] for p in state["players"]] == ["p2"])
            assert next(char for char in lobby["characters"] if char["char_id"] == "resident")["owner_player_id"] is None

            async with connect(resident_ws):
                await http(base, "/api/player/join", {"player_id": "p1", "char_id": "resident"})
                run_id = lobby["run_id"]
                await http(base, "/api/player/ready", {"player_id": "p1", "run_id": run_id})
                main = await http(base, "/api/player/ready", {"player_id": "p2", "run_id": run_id})
                choice = await http(base, "/api/player/choice?player_id=p1")
                submitted = await http(base, "/api/player/choice", {
                    "player_id": "p1", "run_id": run_id, "expected_revision": main["revision"],
                    "request_id": "disconnect-test", "node_id": choice["node_id"],
                    "option_id": choice["options"][0]["option_id"],
                })
            async with connect(resident_ws) as refreshed:
                await receive_snapshot(refreshed, lambda state: state["run_id"] == run_id)
                await asyncio.sleep(grace + 0.15)
                assert await http(base, "/api/world/state") == submitted
            await asyncio.sleep(grace + 0.15)
            assert await http(base, "/api/world/state") == submitted

            await teacher.close()
            cleared = await receive_snapshot(audience, lambda state: state["run_id"] != run_id)
            assert cleared["phase"] == "waiting" and not cleared["players"] and cleared["tick"] == 0
            assert all(char["owner_player_id"] is None for char in cleared["characters"])
            for new_player, role in (("p1", "resident"), ("p2", "teacher")):
                await http(base, "/api/player/join", {"player_id": new_player, "char_id": role})
                await http(base, "/api/player/ready", {"player_id": new_player, "run_id": cleared["run_id"]})
            next_choice = await http(base, "/api/player/choice?player_id=p1")
            assert next_choice["run_id"] == cleared["run_id"] and not next_choice["submitted"]
    print(f"PASS {port.data_source}: last tab releases lobby seat, refresh and one-player drop preserve play, both departures reset")


async def run_checks(run_dir):
    await check_disconnect(run_dir, fixture_port())
    await check_disconnect(run_dir, load_engine(branch_demo=False))
    async with running_app(run_dir) as (base, ws):
        health = await http(base, "/api/health")
        assert health["status"] == "ok" and health["data_source"] == "fixture" and not health["branch_ready"]
        async with connect(ws, proxy=None) as first, connect(ws, proxy=None) as second:
            initial = await receive_snapshot(first, lambda state: state["phase"] == "waiting")
            assert await receive_snapshot(second, lambda state: state["phase"] == "waiting") == initial
            branch = await play_main(base, (first, second), pause_in_main=True)
            assert not branch["branch_ready"] and branch["decision_pending"] is None
            assert (await http(base, "/api/world/step", {}, 409))["error"]["code"] == "branch_not_ready"
            assert (await http(base, "/api/mode", {"mode": "live"}, 409))["error"]["code"] == "branch_not_ready"
            reset = await http(base, "/api/world/reset", {})
            assert reset["run_id"] != branch["run_id"] and all(not row["ready"] for row in reset["players"])
            await receive_snapshot(first, lambda state: state["run_id"] == reset["run_id"])
            await receive_snapshot(second, lambda state: state["run_id"] == reset["run_id"])
            await http(base, f"/api/log?run_id={branch['run_id']}", expected=409)
        async with connect(ws, proxy=None) as reconnected:
            await receive_snapshot(reconnected, lambda state: state["run_id"] == reset["run_id"])
        seen_runs = {initial["run_id"], reset["run_id"]}
        for seed in range(1, 20):
            reset = await http(base, "/api/world/reset", {"seed": seed})
            assert reset["run_id"] not in seen_runs and reset["phase"] == "waiting"
            assert all(not row["ready"] for row in reset["players"])
            seen_runs.add(reset["run_id"])
    print("PASS HTTP + two WebSockets: join/ready, five rounds, waiting, revision conflict, idempotency, handoff, reconnect, 20 resets")

    stub = StubGateway()
    async with running_app(run_dir, technical_branch=True, gateway=stub) as (base, ws):
        await http(base, "/api/mode", {"mode": "live"})
        branch = await play_main(base)
        automatic, automatic_reply = await asyncio.wait_for(stub.requests.get(), 5)
        assert automatic["run_id"] == branch["run_id"] and not automatic["manual"]
        held = await http(base, "/api/world/pause", {})
        automatic_reply.set_result({"selected_option_id": "wait", "basis": [], "trait_keys": []})
        manual_request = asyncio.create_task(http(base, "/api/world/step", {}))
        manual, manual_reply = await asyncio.wait_for(stub.requests.get(), 5)
        assert manual["manual"] and manual["decision_id"] != automatic["decision_id"]
        manual_reply.set_exception(LLMUnavailable("timeout"))
        after = await manual_request
        assert after["paused"] and after["mode"] == "rules" and after["tick"] == held["tick"] + 1
        assert (await http(base, "/api/health"))["last_model_error"] == "timeout"
        rows = await http(base, f"/api/log?run_id={manual['run_id']}")
        assert len([row for row in rows if row["type"] == "llm_fallback"]) == 1
        actions = [row for row in rows if row["type"] == "action"]
        assert len(actions) == 1 and actions[0]["payload"]["decision_source"] == "rules"
        assert actions[0]["payload"]["decision_id"] == manual["decision_id"]

        await http(base, "/api/mode", {"mode": "live"})
        await http(base, "/api/world/resume", {})
        old, old_reply = await asyncio.wait_for(stub.requests.get(), 5)
        reset = await http(base, "/api/world/reset", {})
        assert reset["run_id"] != old["run_id"]
        old_reply.set_result({"selected_option_id": "wait", "basis": [], "trait_keys": []})
        async with connect(ws, proxy=None) as client:
            await receive_snapshot(client, lambda state: state["run_id"] == reset["run_id"])
        assert not any(row["type"] in {"decision", "action", "llm_fallback"}
                       for row in await http(base, f"/api/log?run_id={reset['run_id']}"))
    print("PASS scheduler stub: pause/reset during requests, late response discarded, single manual step and rules fallback")

    stub = StubGateway()
    async with running_app(run_dir, technical_branch=True, gateway=stub) as (base, ws):
        await http(base, "/api/mode", {"mode": "live"})
        async with connect(ws, proxy=None) as client:
            branch = await play_main(base)
            seen = {}
            for _ in range(5):
                context, pending = await asyncio.wait_for(stub.requests.get(), 5)
                char = context["character"]
                seen[char["char_id"]] = char["traits"]["A"]
                pending.set_result({"selected_option_id": "look", "basis": [], "trait_keys": ["A"],
                                    "judgments": [], "explanation": "固定响应技术测试"})
            await receive_snapshot(client, lambda state: state["phase"] == "finished")
        rows = await http(base, f"/api/log?run_id={branch['run_id']}")
        actions = [row["payload"] for row in rows if row["type"] == "action"]
        assert len(actions) == len(seen) == 5 and all(row["decision_source"] == "llm" for row in actions)
        assert seen["resident"] == 0.55 and seen["teacher"] == 0.45
    print("PASS fixed-response wiring: updated traits reached decision context, five agents committed their selected actions")

    stub = StubGateway()
    async with running_app(run_dir, gateway=stub, port=load_engine(branch_demo=True)) as (base, ws):
        await http(base, "/api/mode", {"mode": "live"})
        branch = await play_main(base)
        seen = set()
        while seen != {"resident", "teacher"}:
            context, pending = await asyncio.wait_for(stub.requests.get(), 5)
            actor = context["character"]["char_id"]
            if actor in {"resident", "teacher"}:
                role = await http(base, f"/api/lens/character/{actor}")
                assert context["character"]["traits"] == role["char"]["branch_start_traits"]
                assert context["character"]["traits"] != role["char"]["base_traits"]
                visible = local_context(context)
                assert sum(item["kind"] == "choice" for item in visible["recent_experiences"]) == 5
                assert any(item.get("text") for item in visible["recent_experiences"])
                assert any(item.get("high") == "理性" for item in visible["trait_schema"])
                assert "world" not in visible and "events" not in visible
                seen.add(actor)
            pending.set_result({"selected_option_id": "wait", "basis": [], "trait_keys": [],
                                "judgments": [], "explanation": "固定响应，核对 A 接线"})
        context, pending = await asyncio.wait_for(stub.requests.get(), 5)
        paused = await http(base, "/api/world/pause", {})
        pending.set_result({"selected_option_id": "wait", "basis": [], "trait_keys": [],
                            "judgments": [], "explanation": "迟到响应测试"})
        manual_request = asyncio.create_task(http(base, "/api/world/step", {}))
        manual, answer = await asyncio.wait_for(stub.requests.get(), 5)
        assert manual["manual"] and manual["decision_id"] != context["decision_id"]
        answer.set_exception(LLMUnavailable("timeout"))
        current = await manual_request
        assert current["paused"] and current["mode"] == "rules" and current["tick"] == paused["tick"] + 1
        rows = await http(base, f"/api/log?run_id={branch['run_id']}")
        actions = [row["payload"] for row in rows if row["type"] == "action"]
        assert {row["actor"] for row in actions if row["decision_source"] == "llm"} >= seen
        assert not any(row["decision_id"] == context["decision_id"] for row in actions)
        assert len([row for row in actions if row["decision_id"] == manual["decision_id"]]) == 1
        assert actions[-1]["decision_source"] == "rules"
        fallback = next(row["payload"] for row in rows if row["type"] == "llm_fallback")
        assert fallback["reason"] == "timeout" and isinstance(fallback["elapsed_ms"], int)
        assert (await http(base, "/api/health"))["last_model_error"] == "timeout"

        await http(base, "/api/mode", {"mode": "live"})
        manual_request = asyncio.create_task(http(base, "/api/world/step", {}))
        manual, answer = await asyncio.wait_for(stub.requests.get(), 5)
        answer.set_result({"selected_option_id": "nonexistent", "basis": [], "trait_keys": [],
                           "judgments": [], "explanation": "测试引擎拒绝候选"})
        current = await manual_request
        assert current["paused"] and current["mode"] == "rules" and not current["llm_ok"]
        assert (await http(base, "/api/health"))["last_model_error"] == "engine_rejected_proposal"
        rows = await http(base, f"/api/log?run_id={branch['run_id']}")
        records = [row["payload"] for row in rows if row["type"] == "decision"
                   and row["payload"]["decision_id"] == manual["decision_id"]]
        assert [(row["decision_source"], row["validation_status"]) for row in records] == [
            ("llm", "rejected"), ("rules", "accepted")]
    print("PASS A integration with stub: updated traits and memories, legal execution, pause/late response, timeout and rejection each fall back once")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        asyncio.run(run_checks(Path(folder)))
