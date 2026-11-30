"""Spawn the server over stdio with the official MCP client and call its tools.

Run from the repo root:  python examples/stdio_client.py
Uses a throwaway index file; the sample docs are only read.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client

SAMPLE = Path(__file__).resolve().parent / "sample_docs"


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m", "mcp_local_knowledge",
                "--root", str(SAMPLE),
                "--db", str(Path(tmp) / "index.sqlite"),
                "serve",
            ],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                print("tools:", sorted(t.name for t in tools.tools))
                calls = [
                    ("search_knowledge", {"query": "incident lead", "limit": 2}),
                    ("read_lines", {"path": "onboarding.md", "start_line": 12, "end_line": 14}),
                    ("read_lines", {"path": "../../README.md"}),
                    ("index_status", {}),
                ]
                for name, args in calls:
                    result = await session.call_tool(name, args)
                    print(f"\n{name} {json.dumps(args)}")
                    print(json.dumps(result.structured_content, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
