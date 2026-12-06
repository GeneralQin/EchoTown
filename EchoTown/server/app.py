import asyncio
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .engine_port import ROOT, ApiError, load_engine
from .fixture import FixtureError
from .session import Session


class JoinRequest(BaseModel):
    player_id: str = Field(min_length=1, max_length=100)
    char_id: str = Field(min_length=1, max_length=100)


class ReadyRequest(BaseModel):
    player_id: str = Field(min_length=1, max_length=100)
    run_id: str = Field(min_length=1, max_length=100)


class ChoiceSubmission(ReadyRequest):
    request_id: str = Field(min_length=1, max_length=100)
    node_id: str = Field(min_length=1, max_length=100)
    option_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(strict=True, ge=0)


class LeaveRequest(BaseModel):
    player_id: str = Field(min_length=1, max_length=100)


class ResetRequest(BaseModel):
    seed: int | None = Field(default=None, strict=True)


class ModeRequest(BaseModel):
    mode: Literal["live", "rules"]


def error_response(status, code, message):
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def create_app(port=None, gateway=None, run_dir=ROOT / "runs", *, disconnect_grace=8):
    @asynccontextmanager
    async def lifespan(_app):
        try:
            await asyncio.to_thread(run_dir.mkdir, parents=True, exist_ok=True)
            session.publish()
            yield
        finally:
            await session.shutdown()

    app = FastAPI(title="EchoTown", lifespan=lifespan)
    session = Session(port or load_engine(), run_dir, gateway, disconnect_grace=disconnect_grace)

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, exc: ApiError):
        return error_response(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def invalid_body(_request: Request, _exc: RequestValidationError):
        return error_response(400, "invalid_input", "请求缺少必填字段或字段类型有误。")

    @app.exception_handler(ValueError)
    async def engine_error(_request: Request, exc: ValueError):
        code = getattr(exc, "code", "engine_rejected")
        if code in {"unknown_character", "unknown_fact", "not_found"}:
            status = 404
        elif code in {"unknown_player", "forbidden", "not_owner"}:
            status = 403
        elif code in {"invalid_character", "invalid_option", "invalid_input"}:
            status = 400
        else:
            status = 409
        message = str(exc) if isinstance(exc, FixtureError) else "引擎拒绝了该操作，请刷新状态。"
        return error_response(status, code, message)

    @app.get("/api/health")
    async def health():
        async with session.lock:
            state = session.snapshot()
            return {"status": "ok", **{key: state[key] for key in (
                "phase", "mode", "run_id", "data_source", "integration_status", "branch_ready", "branch_source", "llm_ok",
            )}, "llm_configured": session.gateway.configured, "last_model_error": session.last_model_error}

    @app.get("/api/world/state")
    async def world_state():
        async with session.lock:
            return session.snapshot()

    @app.post("/api/world/reset")
    async def reset(body: ResetRequest | None = None):
        return await session.mutate("reset", body.seed if body else None)

    @app.post("/api/world/pause")
    async def pause(request: Request):
        await request.body()
        return await session.mutate("set_paused", True)

    @app.post("/api/world/resume")
    async def resume(request: Request):
        await request.body()
        return await session.mutate("set_paused", False)

    @app.post("/api/world/step")
    async def step(request: Request):
        await request.body()
        return await session.step(manual=True)

    @app.post("/api/mode")
    async def mode(body: ModeRequest):
        return await session.set_mode(body.mode)

    @app.post("/api/player/join")
    async def join(body: JoinRequest):
        return await session.mutate("join_player", body.player_id, body.char_id)

    @app.post("/api/player/leave")
    async def leave(body: LeaveRequest):
        return await session.mutate("leave_player", body.player_id)

    @app.post("/api/player/ready")
    async def ready(body: ReadyRequest):
        return await session.mutate("ready_player", body.player_id, body.run_id)

    @app.get("/api/player/choice")
    async def current_choice(player_id: str):
        async with session.lock:
            return session.port.current_choice(player_id)

    @app.post("/api/player/choice")
    async def choose(body: ChoiceSubmission):
        return await session.submit_choice(body.model_dump())

    @app.get("/api/lens/character/{char_id}")
    async def lens_character(char_id: str):
        async with session.lock:
            if not any(char["char_id"] == char_id for char in session.snapshot()["characters"]):
                raise ApiError(404, "unknown_character", "找不到该角色。")
            return session.engine.lens_character(char_id)

    @app.get("/api/lens/chain/{fact_id}")
    async def lens_chain(fact_id: str):
        async with session.lock:
            try:
                result = session.engine.lens_chain(fact_id)
            except KeyError:
                result = None
            if result is None:
                raise ApiError(404, "unknown_fact", "找不到该事实的传播链。")
            return result

    @app.get("/api/log")
    async def log(run_id: str, since: int = Query(default=0, ge=0)):
        async with session.lock:
            session.ensure_current_run(run_id)
            return session.engine.log(since)

    @app.websocket("/ws")
    async def stream(socket: WebSocket, player_id: str | None = Query(default=None, min_length=1, max_length=100)):
        await socket.accept()
        queue = asyncio.Queue(maxsize=128)
        await session.subscribe(queue, player_id)

        async def writer():
            while True:
                await socket.send_json(await queue.get())

        async def watch_disconnect():
            while (await socket.receive())["type"] != "websocket.disconnect":
                pass

        workers = (asyncio.create_task(writer()), asyncio.create_task(watch_disconnect()))
        try:
            done, _ = await asyncio.wait(workers, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except WebSocketDisconnect:
            pass
        finally:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            await session.unsubscribe(queue, player_id)

    return app


app = create_app()
