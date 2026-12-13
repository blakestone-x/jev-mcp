"""Run the Jev MCP server over stdio."""

import argparse

from . import __version__


def main() -> None:
    """Show local diagnostics or start the official stdio transport."""

    parser = argparse.ArgumentParser(
        prog="jev-mcp",
        description="Start the Jev MCP server over stdio. With no arguments it waits for an MCP client on stdin.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    _, unknown = parser.parse_known_args()
    if unknown:
        parser.error("unexpected arguments; see --help")

    from .server import mcp

    mcp.run("stdio")


if __name__ == "__main__":
    main()
