import asyncio
from pathlib import Path
import socket
import sys

import uvicorn

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here / "backend"))
sys.path.insert(0, str(here))
sys.path.insert(0, str(here / "ab"))
from branch_service import app


async def main():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        while not server.started and not task.done():
            await asyncio.sleep(.02)
        if server.started:
            print("READY", listener.getsockname()[1], flush=True)
        await task


if __name__ == "__main__":
    asyncio.run(main())
