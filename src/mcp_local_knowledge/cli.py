"""Command line entry point: serve over stdio, or index and search from a terminal."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .index import KnowledgeIndex
from .paths import resolve_root
from .server import build_server, default_db_path


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mcp-local-knowledge", description=__doc__)
    p.add_argument(
        "--root",
        default=os.environ.get("MCP_LOCAL_KNOWLEDGE_ROOT"),
        help="authorized folder (or env MCP_LOCAL_KNOWLEDGE_ROOT)",
    )
    p.add_argument("--db", default=os.environ.get("MCP_LOCAL_KNOWLEDGE_DB"), help="SQLite file")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="run the MCP server on stdio")
    sub.add_parser("index", help="(re)index the folder and print a JSON report")
    s = sub.add_parser("search", help="search from the terminal")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=5)
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not args.root:
        print("error: pass --root or set MCP_LOCAL_KNOWLEDGE_ROOT", file=sys.stderr)
        return 2
    try:
        root = resolve_root(args.root)
    except (FileNotFoundError, NotADirectoryError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.cmd == "serve":
        build_server(root, args.db).run("stdio")
        return 0
    index = KnowledgeIndex(root, Path(args.db) if args.db else default_db_path(root))
    try:
        report = index.reindex()
        if args.cmd == "index":
            print(json.dumps({**report.as_dict(), **index.stats()}, indent=2))
        else:
            hits = index.search(args.query, args.limit)
            print(json.dumps([h.as_dict() for h in hits], indent=2, ensure_ascii=False))
    finally:
        index.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
