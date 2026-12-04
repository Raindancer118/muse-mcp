"""One shared HTTP server (MCP_HTTP_PORT) serves several Claude sessions at once."""
import asyncio
import os
import socket
import subprocess
import sys
import time

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client as streamablehttp_client


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_two_sessions_share_one_http_server():
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-c", "from musemcp.server import main; main()"],
                            env=dict(os.environ, MCP_HTTP_PORT=str(port)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)

        async def one():
            async with streamablehttp_client(f"http://127.0.0.1:{port}/mcp") as (r, w, *_):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    return "free_images" in {t.name for t in (await s.list_tools()).tools}

        async def both():
            return await asyncio.gather(one(), one())

        assert asyncio.run(both()) == [True, True]
    finally:
        proc.terminate()
        proc.wait(timeout=10)
