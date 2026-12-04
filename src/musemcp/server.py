"""Entry point: one MCP server with image and music tools."""
import os

from .app import mcp, _line  # noqa: F401 (re-exported for tests and callers)
from . import images, music_tools  # noqa: F401 (register tools)


def main():
    """stdio per session; with MCP_HTTP_PORT one shared streamable-HTTP server (/mcp) for every Claude session."""
    port = os.environ.get("MCP_HTTP_PORT")
    if port:
        mcp.run(transport="streamable-http", host="127.0.0.1", port=int(port))
    else:
        mcp.run()


if __name__ == "__main__":
    main()
