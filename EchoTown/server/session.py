import asyncio
from copy import deepcopy
import json
from pathlib import Path
import re
from time import monotonic

from .engine_port import ApiError, EnginePort
from .model import LLMGateway, LLMUnavailable
from .model_preflight import PREFLIGHT_CONTEXT


class Session:
    def __init__(self, port: EnginePort, run_dir: Path, gateway=None, *, disconnect_grace):
        self.port = port
        self.engine = port.engine
        self.gateway = gateway if gateway is not None else LLMGateway()
        self.run_dir = run_dir
        self.lock = asyncio.Lock()
        self.subscribers = {}
        self.disconnect_grace = disconnect_grace
        self.player_connections: dict[str, int] = {}
        self.disconnect_tasks: dict[str, asyncio.Task] = {}
        self.offline_players: set[str] = set()
        self.last_model_error = None
        self.llm_ok = False
        self.recorded_run = None
        self.recorded_seq = 0
        self.choice_receipts = {}
        self.generation = 0
        self.auto_task = None
        self.tasks = set()
        self.mode_preflight = asyncio.Lock()
        self.mode_request = 0

    def snapshot(self):
        return {**self.port.snapshot(), "llm_ok": self.llm_ok}

    def socket_snapshot(self, state, player_id):
        message = {"type": "snapshot", "data": state, "choice": None}
        if state["phase"] == "main" and any(row["player_id"] == player_id for row in state["players"]):
            message["choice"] = self.port.current_choice(player_id)
        return message

    def publish(self):
        """Read only the current run's new events and publish once per state update."""
        state = self.snapshot()
        run_id = state["run_id"]
        if self.recorded_run != run_id:
            self.recorded_run, self.recorded_seq = run_id, 0
        events = list(self.engine.log(self.recorded_seq))
        if events:
            if re.fullmatch(r"[A-Za-z0-9_-]+", run_id) is None:
                raise RuntimeError("Engine returned a run_id unsuitable for event storage")
            if self.port.data_source == "fixture":
                dest = self.run_dir / "fixture"
            elif self.port.branch_source == "fixture":
                dest = self.run_dir / "branch-demo"
            else:
                dest = self.run_dir
            dest.mkdir(parents=True, exist_ok=True)
            lines = [json.dumps(event, ensure_ascii=False, allow_nan=False) for event in events]
            with (dest / f"{run_id}.jsonl").open("a", encoding="utf-8") as log:
                log.write("\n".join(lines) + "\n")
            self.recorded_seq = events[-1]["seq"]
        # WebSocket writers run independently of state updates. A slow peer can refill via HTTP.
        for queue, player_id in self.subscribers.items():
            if queue.qsize() + len(events) + 1 > queue.maxsize:
                while not queue.empty():
                    queue.get_nowait()
            else:
                for event in events:
                    queue.put_nowait({"type": "event", "data": event})
            queue.put_nowait(self.socket_snapshot(state, player_id))
        return state

    def ensure_current_run(self, run_id):
        if run_id != self.snapshot()["run_id"]:
            raise ApiError(409, "stale_run", "对局已变更，请刷新状态。")

    async def mutate(self, operation, *args):
        async with self.lock:
            return self._mutate_locked(operation, *args)

    def _mutate_locked(self, operation, *args, **kwargs):
        before = self.snapshot()
        getattr(self.engine, operation)(*args, **kwargs)
        if operation == "reset":
            self.choice_receipts.clear()
            if not kwargs.get("clear_players"):
                for player_id in sorted(self.offline_players):
                    self.engine.leave_player(player_id)
            self.offline_players.clear()
        elif operation == "leave_player":
            self.offline_players.discard(args[0])
        after = self.snapshot()
        if (before["run_id"], before["paused"], before["mode"]) != (
            after["run_id"], after["paused"], after["mode"]
        ):
            self.invalidate()
        state = self.publish()
        self.schedule()
        return state

    async def subscribe(self, queue, player_id):
        async with self.lock:
            queue.put_nowait(self.socket_snapshot(self.snapshot(), player_id))
            self.subscribers[queue] = player_id
            if player_id is not None:
                self.player_connections[player_id] = self.player_connections.get(player_id, 0) + 1
                self.offline_players.discard(player_id)
                if task := self.disconnect_tasks.pop(player_id, None):
                    task.cancel()

    async def unsubscribe(self, queue, player_id):
        async with self.lock:
            self.subscribers.pop(queue, None)
            if player_id is None:
                return
            if self.player_connections[player_id] > 1:
                self.player_connections[player_id] -= 1
                return
            del self.player_connections[player_id]
            task = asyncio.create_task(self._expire_disconnection(player_id))
            self.disconnect_tasks[player_id] = task
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def _expire_disconnection(self, player_id):
        await asyncio.sleep(self.disconnect_grace)
        async with self.lock:
            if self.disconnect_tasks.get(player_id) is not asyncio.current_task():
                return
            del self.disconnect_tasks[player_id]
            state = self.snapshot()
            seated = {player["player_id"] for player in state["players"]}
            if player_id not in seated:
                return
            self.offline_players.add(player_id)
            if state["phase"] == "waiting":
                self._mutate_locked("leave_player", player_id)
            elif seated <= self.offline_players:
                self._mutate_locked("reset", clear_players=True)

    async def submit_choice(self, submission):
        async with self.lock:
            state = self.snapshot()
            self.ensure_current_run(submission["run_id"])
            key = (submission["player_id"], submission["request_id"])
            payload = (submission["node_id"], submission["option_id"])
            receipt = self.choice_receipts.get(key)
            if receipt is not None:
                if receipt[0] != payload:
                    raise ApiError(409, "request_conflict", "该请求编号已用于另一项选择。")
                return receipt[1]
            if state["revision"] != submission["expected_revision"]:
                raise ApiError(409, "stale_revision", "状态已更新，请检查本轮选项。")
            if state["phase"] != "main" or state["paused"]:
                raise ApiError(409, "wrong_phase", "当前无法提交主线选项。")
            self.engine.submit_choice(submission)
            state = self.publish()
            self.choice_receipts[key] = (payload, deepcopy(state))
            self.schedule()
            return state

    def invalidate(self):
        self.generation += 1
        if self.auto_task is not None:
            self.auto_task.cancel()
            self.auto_task = None

    def schedule(self):
        state = self.snapshot()
        if self.auto_task is None and state["branch_ready"] and state["phase"] == "branch" and not state["paused"]:
            self.auto_task = asyncio.create_task(self.auto_progress())
            self.tasks.add(self.auto_task)
            self.auto_task.add_done_callback(self.tasks.discard)

    async def auto_progress(self):
        try:
            # Give observer clients time to render each action, starting at handoff.
            delay = 1 if self.port.data_source == "server" else 0
            while True:
                await asyncio.sleep(delay)
                state = await self.step(manual=False)
                if state is None or state["phase"] != "branch":
                    break
        except asyncio.CancelledError:
            raise
        except Exception:
            async with self.lock:
                if self.auto_task is asyncio.current_task():
                    self.last_model_error = "scheduler_error"
                    self.engine.set_paused(True)
                    self.publish()
        finally:
            if self.auto_task is asyncio.current_task():
                self.auto_task = None

    async def shutdown(self):
        self.invalidate()
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def set_mode(self, mode):
        if mode == "rules":
            async with self.lock:
                self.mode_request += 1
                before = self.snapshot()
                if before["mode"] != "rules":
                    self.engine.set_mode("rules")
                    self.invalidate()
                    state = self.publish()
                    self.schedule()
                    return state
                return before
        if self.mode_preflight.locked():
            raise ApiError(409, "preflight_pending", "模型预检正在进行。")
        async with self.mode_preflight:
            async with self.lock:
                before = self.snapshot()
                if not before["branch_ready"]:
                    raise ApiError(409, "branch_not_ready", "分任务配置待接入。")
                if before["mode"] == "live":
                    return before
                generation = self.generation
                mode_request = self.mode_request
            try:
                await self.gateway.decide(deepcopy(PREFLIGHT_CONTEXT))
            except LLMUnavailable as exc:
                async with self.lock:
                    if self.generation == generation and self.mode_request == mode_request:
                        self.llm_ok = False
                        self.last_model_error = exc.reason
                        self.publish()
                raise ApiError(503, "llm_unavailable", "模型预检失败，请查看健康接口中的错误分类。") from None
            async with self.lock:
                if self.generation != generation or self.mode_request != mode_request:
                    raise ApiError(409, "stale_preflight", "预检期间状态已切换，请重新发起。")
                self.engine.set_mode("live")
                self.llm_ok = True
                self.last_model_error = None
                self.invalidate()
                state = self.publish()
                self.schedule()
                return state

    async def step(self, manual):
        async with self.lock:
            state = self.snapshot()
            allowed = state["branch_ready"] and state["phase"] == "branch" and state["paused"] == manual
            if not allowed:
                if manual:
                    code = "branch_not_ready" if not state["branch_ready"] else "step_unavailable"
                    raise ApiError(409, code, "仅可在已配置的暂停分任务中单步。")
                return None
            context = self.engine.prepare_step(manual=manual)
            if context is None:
                if manual:
                    raise ApiError(409, "step_unavailable", "当前没有可单步提交的决策。")
                return None
            original = deepcopy(context)
            state = self.publish()
            generation = self.generation
            source = "llm" if state["mode"] == "live" else "rules"

        error = None
        proposal = None
        start = monotonic()
        if source == "llm":
            try:
                proposal = await self.gateway.decide(deepcopy(original))
            except LLMUnavailable as exc:
                error = exc.reason
        elapsed_ms = round((monotonic() - start) * 1000)

        async with self.lock:
            current = self.snapshot()
            pending = current.get("decision_pending") or {}
            if (self.generation != generation or current["run_id"] != original["run_id"]
                    or current["revision"] != original["revision"]
                    or pending.get("decision_id") != original["decision_id"]
                    or pending.get("manual") != manual or current["paused"] != manual):
                if manual:
                    raise ApiError(409, "stale_decision", "状态已切换，单步决策已作废。")
                return None

            if source == "llm" and error is None:
                try:
                    if hasattr(self.engine, "fail_decision"):
                        self.engine.commit_decision(original, proposal, "llm", elapsed_ms=elapsed_ms)
                    else:
                        self.engine.commit_decision(original, proposal, "llm")
                except ValueError as exc:
                    if getattr(exc, "code", "invalid_proposal") == "stale_decision":
                        raise
                    error = "engine_rejected_proposal"
                else:
                    # A may atomically accept a rules fallback when the proposal is invalid.
                    if self.engine.snapshot()["mode"] == "rules":
                        self.llm_ok = False
                        self.last_model_error = "engine_rejected_proposal"
                    else:
                        self.llm_ok = True
                        self.last_model_error = None
                    return self.publish()

            if error is not None:
                if hasattr(self.engine, "fail_decision"):
                    self.engine.fail_decision(original, error, elapsed_ms=elapsed_ms)
                else:
                    fallback = self.port.rule_decide(deepcopy(original))
                    self.engine.commit_fallback(original, fallback, error, elapsed_ms)
                self.llm_ok = False
                self.last_model_error = error
            else:
                fallback = self.port.rule_decide(deepcopy(original))
                self.engine.commit_decision(original, fallback, "rules")
            return self.publish()
