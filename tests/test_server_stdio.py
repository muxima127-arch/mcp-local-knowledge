"""End to end: spawn the real server over stdio and call its tools with the MCP client."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client


async def _session_calls(root: Path, db: Path, calls: list[tuple[str, dict[str, Any]]]):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_local_knowledge", "--root", str(root), "--db", str(db), "serve"],
    )
    out = []
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name for t in (await session.list_tools()).tools}
            for name, args in calls:
                res = await session.call_tool(name, args)
                out.append(res.structured_content)
    return tools, out


def run(root: Path, db: Path, calls: list[tuple[str, dict[str, Any]]]):
    return asyncio.run(asyncio.wait_for(_session_calls(root, db, calls), timeout=60))


def test_tools_search_and_reindex_over_stdio(root: Path, tmp_path: Path) -> None:
    new_file = root / "later.md"

    tools, (first,) = run(root, tmp_path / "s.sqlite", [("search_knowledge", {"query": "later"})])
    assert tools == {"search_knowledge", "reindex", "read_lines", "index_status"}
    assert first["count"] == 0

    new_file.write_text("Added after the server started: later topic.\n")
    _, (before, rep, after) = run(
        root,
        tmp_path / "s.sqlite",
        [
            ("search_knowledge", {"query": "later topic"}),
            ("reindex", {}),
            ("search_knowledge", {"query": "later topic"}),
        ],
    )
    # the server reindexes at startup, so the file is already visible in this session
    assert before["count"] == 1 and after["count"] == 1
    assert rep["unchanged"] >= 3
    assert after["results"][0]["file"] == "later.md"
    assert after["results"][0]["start_line"] == 1


def test_reindex_tool_picks_up_change_made_while_server_is_running(
    root: Path, tmp_path: Path
) -> None:
    async def scenario() -> tuple[int, dict[str, Any], int]:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "mcp_local_knowledge", "--root", str(root),
                  "--db", str(tmp_path / "live.sqlite"), "serve"],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()
                a = await s.call_tool("search_knowledge", {"query": "zeppelin"})
                (root / "z.md").write_text("The zeppelin landed at noon.\n")
                rep = await s.call_tool("reindex", {})
                b = await s.call_tool("search_knowledge", {"query": "zeppelin"})
                assert a.structured_content and rep.structured_content and b.structured_content
                return (
                    a.structured_content["count"],
                    rep.structured_content,
                    b.structured_content["count"],
                )

    before, report, after = asyncio.run(asyncio.wait_for(scenario(), timeout=60))
    assert before == 0
    assert report["added"] == ["z.md"]
    assert after == 1


def test_read_lines_refuses_escape_over_stdio(root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("TOPSECRET\n")
    (root / "evil.md").symlink_to(outside)
    _, (ok, dotdot, absolute, link) = run(
        root,
        tmp_path / "r.sqlite",
        [
            ("read_lines", {"path": "a.md", "start_line": 3, "end_line": 4}),
            ("read_lines", {"path": "../outside.md"}),
            ("read_lines", {"path": str(outside)}),
            ("read_lines", {"path": "evil.md"}),
        ],
    )
    assert ok["lines"][0] == {"line": 3, "text": "The deploy runs on Thursday."}
    for refused in (dotdot, absolute, link):
        assert refused["error"].startswith("refused:")
        assert "TOPSECRET" not in str(refused)


@pytest.mark.skipif(sys.platform == "win32", reason="posix env handling")
def test_missing_root_exits_with_error(tmp_path: Path) -> None:
    import subprocess

    proc = subprocess.run(
        [sys.executable, "-m", "mcp_local_knowledge", "--root", str(tmp_path / "nope"), "index"],
        capture_output=True, text=True, env={**os.environ},
    )
    assert proc.returncode == 2
    assert "error" in proc.stderr
