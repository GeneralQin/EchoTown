"""Serve the original Windows game and its independent story extension on one origin."""
import argparse
import asyncio
import getpass
import http.client
import ipaddress
import mimetypes
import os
from pathlib import Path
import socket
import subprocess
import sys
import webbrowser

import uvicorn
from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles


HERE = Path(__file__).resolve().parent
GAME = HERE.parent / "EchoTown"
WEB = GAME / "web" / "dist"
sys.dont_write_bytecode = True


def listen(host, port, allow_alternative=False):
    sock = socket.socket()
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind((host, port))
    except OSError:
        if not allow_alternative:
            sock.close()
            raise
        sock.bind((host, 0))
    return sock


def build_app(branch_port):
    sys.path.insert(0, str(GAME))
    from server.app import create_app
    from server.engine_port import load_engine

    app = create_app(port=load_engine(branch_demo=False), run_dir=HERE / "saves" / "mainline")

    @app.get("/", include_in_schema=False)
    def mainline():
        return FileResponse(HERE / "mainline.html")

    @app.get("/game/", include_in_schema=False)
    def original():
        return FileResponse(WEB / "index.html")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(status_code=204)

    @app.api_route("/api/branch/{path:path}", methods=["GET", "POST"])
    async def branch_api(path: str, request: Request):
        # Route only to the extension process started by this launcher.
        uri = request.scope["raw_path"].decode("ascii")
        query = request.scope["query_string"]
        if query:
            uri += "?" + query.decode("ascii")
        body = await request.body()
        def forward():
            conn = http.client.HTTPConnection("127.0.0.1", branch_port, timeout=50)
            try:
                conn.request(request.method, uri, body, {"Content-Type": "application/json"})
                upstream = conn.getresponse()
                return Response(upstream.read(), status_code=upstream.status,
                                headers={"Content-Type": upstream.getheader("Content-Type", "application/json"),
                                         "Cache-Control": "no-store"})
            finally:
                conn.close()
        try:
            return await asyncio.to_thread(forward)
        except (OSError, http.client.HTTPException):
            return JSONResponse({"detail": "支线服务暂时不可用，请重试。"}, status_code=503)

    mimetypes.add_type("application/javascript", ".js")
    app.mount("/bridge", StaticFiles(directory=HERE / "bridge"), name="bridge")
    app.mount("/branch", StaticFiles(directory=HERE / "frontend", html=True), name="branch")
    app.mount("/", StaticFiles(directory=WEB, html=True), name="original")
    return app


async def serve(args):
    with listen(args.host, args.port, allow_alternative=True) as public:
        origin = f"http://{args.host}:{public.getsockname()[1]}"
        env = os.environ.copy()
        env["ECHO_HOST_URL"] = origin
        env["ECHO_AB_ROOT"] = str(HERE / "ab")
        env.setdefault("ECHO_LLM_BASE_URL", "https://api.openai-next.com/v1")
        env.setdefault("ECHO_LLM_MODEL", "gpt-6.1-sol")
        if args.ask_key and not env.get("ECHO_LLM_KEY"):
            env["ECHO_LLM_KEY"] = getpass.getpass("API Key（回车使用规则模式）: ").strip()
        child = subprocess.Popen([sys.executable, "-B", "-X", "utf8", str(HERE / "branch_worker.py")],
                                 env=env, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                                 cwd=str(HERE), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            greeting = await asyncio.wait_for(asyncio.to_thread(child.stdout.readline), 15)
            if not greeting.startswith("READY "):
                raise RuntimeError("支线服务启动失败，请查看窗口中的异常。")
            port = int(greeting.split()[1])
            app = build_app(port)
            service = uvicorn.Server(uvicorn.Config(app, log_level="warning", ws="websockets"))
            task = asyncio.create_task(service.serve(sockets=[public]))
            while not service.started and not task.done():
                await asyncio.sleep(.05)
            if service.started:
                print(f"完整游戏  {origin}/\n直接体验支线  {origin}/branch/\n保持窗口开启。按 Ctrl+C 退出。", flush=True)
                if not args.no_browser:
                    webbrowser.open(origin + "/")
            await task
        finally:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=8)
            child.stdout.close()


if __name__ == "__main__":
    def local_ipv4(value):
        try:
            address = ipaddress.IPv4Address(value)
        except ValueError as error:
            raise argparse.ArgumentTypeError("请输入本机的 IPv4 地址。") from error
        if address.is_loopback or any(address in network for network in (
            ipaddress.IPv4Network("10.0.0.0/8"),
            ipaddress.IPv4Network("172.16.0.0/12"),
            ipaddress.IPv4Network("192.168.0.0/16"),
        )):
            return str(address)
        raise argparse.ArgumentTypeError("请输入本机回环地址或所在局域网的 IPv4 地址。")

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--host", type=local_ipv4, default="127.0.0.1")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--ask-key", action="store_true")
    try:
        asyncio.run(serve(parser.parse_args()))
    except KeyboardInterrupt:
        pass
