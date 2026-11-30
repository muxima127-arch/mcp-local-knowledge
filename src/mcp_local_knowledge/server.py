"""MCP server (stdio) exposing search, reindex and line-range reading tools."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from .index import KnowledgeIndex
from .paths import PathRefusedError, resolve_root, safe_resolve

MAX_LINES_PER_READ = 200


def default_db_path(root: Path) -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    digest = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    return base / "mcp-local-knowledge" / f"{digest}.sqlite"


def build_server(root: str | Path, db_path: str | Path | None = None) -> MCPServer:
    root_path = resolve_root(root)
    index = KnowledgeIndex(root_path, Path(db_path) if db_path else default_db_path(root_path))
    index.reindex()

    server = MCPServer(
        "local-knowledge",
        instructions=(
            "Search Markdown and TXT notes under one authorized folder. Results carry the "
            "relative file path and line numbers. Call reindex after files change."
        ),
    )

    @server.tool()
    def search_knowledge(query: str, limit: int = 5) -> dict[str, Any]:
        """Full-text search. Returns hits with file, start_line, end_line and matched_lines."""
        hits = index.search(query, limit)
        return {"query": query, "count": len(hits), "results": [h.as_dict() for h in hits]}

    @server.tool()
    def reindex() -> dict[str, Any]:
        """Rescan the authorized folder; add, update and remove changed files."""
        return {**index.reindex().as_dict(), **index.stats()}

    @server.tool()
    def read_lines(path: str, start_line: int = 1, end_line: int = 40) -> dict[str, Any]:
        """Read a line range (1-based, inclusive) of an indexed file inside the folder."""
        try:
            real = safe_resolve(root_path, path)
        except PathRefusedError as exc:
            return {"error": f"refused: {exc}"}
        lines = real.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(1, start_line)
        end = min(len(lines), end_line, start + MAX_LINES_PER_READ - 1)
        return {
            "file": real.relative_to(root_path).as_posix(),
            "start_line": start,
            "end_line": end,
            "total_lines": len(lines),
            "lines": [{"line": n, "text": lines[n - 1]} for n in range(start, end + 1)],
        }

    @server.tool()
    def index_status() -> dict[str, Any]:
        """Number of indexed files and chunks."""
        return index.stats()

    return server
