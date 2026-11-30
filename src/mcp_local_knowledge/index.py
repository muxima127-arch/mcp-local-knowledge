"""SQLite (FTS5) index of Markdown and TXT files with line level provenance."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .paths import ALLOWED_SUFFIXES, is_inside

MAX_FILE_BYTES = 1_000_000
MAX_CHUNK_LINES = 20
SKIP_DIRS = frozenset({"node_modules", "__pycache__", "venv", "env"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_file ON chunks(file_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    body, content='chunks', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, body) VALUES (new.id, new.body);
END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, body) VALUES ('delete', old.id, old.body);
END;
"""

_WORD = re.compile(r"\w+", re.UNICODE)


@dataclass
class ReindexReport:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: int = 0
    refused: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "added": self.added,
            "updated": self.updated,
            "removed": self.removed,
            "unchanged": self.unchanged,
            "refused": self.refused,
        }


@dataclass(frozen=True)
class Hit:
    file: str
    start_line: int
    end_line: int
    matched_lines: list[dict[str, object]]
    score: float

    def as_dict(self) -> dict[str, object]:
        return {
            "file": self.file,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "matched_lines": self.matched_lines,
            "score": round(self.score, 4),
        }


def tokenize(query: str) -> list[str]:
    return [t.lower() for t in _WORD.findall(query)]


def chunk_lines(lines: list[str]) -> list[tuple[int, int, str]]:
    """Split into chunks of consecutive non blank lines (max MAX_CHUNK_LINES each).

    Returns (start_line, end_line, text) with 1-based inclusive line numbers.
    """
    chunks: list[tuple[int, int, str]] = []
    start: int | None = None
    for i, line in enumerate(lines, start=1):
        blank = not line.strip()
        if start is None:
            if not blank:
                start = i
        elif blank or i - start >= MAX_CHUNK_LINES:
            end = i - 1
            chunks.append((start, end, "\n".join(lines[start - 1 : end])))
            start = None if blank else i
    if start is not None:
        chunks.append((start, len(lines), "\n".join(lines[start - 1 :])))
    return chunks


class KnowledgeIndex:
    def __init__(self, root: Path, db_path: Path) -> None:
        self.root = root
        db_path.parent.mkdir(parents=True, exist_ok=True)
        # The MCP server runs sync tools in worker threads; a lock serializes access.
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.RLock()
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # -- discovery -------------------------------------------------------
    def _discover(self, report: ReindexReport) -> dict[str, Path]:
        """Map relative posix path -> real file path, refusing escaping symlinks."""
        found: dict[str, Path] = {}
        for dirpath, dirnames, filenames in os.walk(self.root, followlinks=False):
            keep = []
            for d in dirnames:
                full = Path(dirpath) / d
                if d.startswith(".") or d in SKIP_DIRS:
                    continue
                if full.is_symlink():
                    target = full.resolve()
                    reason = (
                        "directory symlink not followed"
                        if is_inside(self.root, target)
                        else "directory symlink escapes the authorized folder"
                    )
                    report.refused.append({"path": self._rel(full), "reason": reason})
                    continue
                keep.append(d)
            dirnames[:] = keep
            for name in filenames:
                full = Path(dirpath) / name
                if name.startswith(".") or full.suffix.lower() not in ALLOWED_SUFFIXES:
                    continue
                rel = self._rel(full)
                try:
                    real = full.resolve(strict=True)
                except (OSError, RuntimeError):
                    report.refused.append({"path": rel, "reason": "unresolvable or broken link"})
                    continue
                if not is_inside(self.root, real):
                    report.refused.append(
                        {"path": rel, "reason": "symlink escapes the authorized folder"}
                    )
                    continue
                if real.stat().st_size > MAX_FILE_BYTES:
                    report.refused.append({"path": rel, "reason": "file larger than 1 MB"})
                    continue
                found[rel] = real
        return found

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    # -- indexing --------------------------------------------------------
    def reindex(self) -> ReindexReport:
        with self._lock:
            return self._reindex()

    def _reindex(self) -> ReindexReport:
        report = ReindexReport()
        found = self._discover(report)
        known = {
            row[0]: (row[1], row[2], row[3], row[4])
            for row in self.conn.execute("SELECT path, id, size, mtime_ns, sha256 FROM files")
        }
        with self.conn:
            for rel in sorted(set(known) - set(found)):
                self.conn.execute("DELETE FROM files WHERE id = ?", (known[rel][0],))
                report.removed.append(rel)
            for rel, real in sorted(found.items()):
                st = real.stat()
                old = known.get(rel)
                if old and old[1] == st.st_size and old[2] == st.st_mtime_ns:
                    report.unchanged += 1
                    continue
                data = real.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                if old and old[3] == digest:
                    self.conn.execute(
                        "UPDATE files SET size=?, mtime_ns=? WHERE id=?",
                        (st.st_size, st.st_mtime_ns, old[0]),
                    )
                    report.unchanged += 1
                    continue
                if old:
                    self.conn.execute("DELETE FROM files WHERE id = ?", (old[0],))
                cur = self.conn.execute(
                    "INSERT INTO files(path, size, mtime_ns, sha256) VALUES (?,?,?,?)",
                    (rel, st.st_size, st.st_mtime_ns, digest),
                )
                file_id = cur.lastrowid
                lines = data.decode("utf-8", errors="replace").splitlines()
                self.conn.executemany(
                    "INSERT INTO chunks(file_id, start_line, end_line, body) VALUES (?,?,?,?)",
                    [(file_id, s, e, t) for s, e, t in chunk_lines(lines)],
                )
                (report.updated if old else report.added).append(rel)
        return report

    def stats(self) -> dict[str, int]:
        with self._lock:
            return self._stats()

    def _stats(self) -> dict[str, int]:
        files = self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        chunks = self.conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return {"files": files, "chunks": chunks}

    # -- search ----------------------------------------------------------
    def search(self, query: str, limit: int = 5) -> list[Hit]:
        with self._lock:
            return self._search(query, limit)

    def _search(self, query: str, limit: int) -> list[Hit]:
        terms = tokenize(query)
        if not terms:
            return []
        limit = max(1, min(limit, 50))
        for joiner in (" AND ", " OR "):
            fts = joiner.join(f'"{t}"' for t in terms)
            rows = self._run(fts, limit)
            if rows or len(terms) == 1:
                break
        hits = []
        for path, start, end, body, rank in rows:
            body_lines = body.split("\n")
            matched = [
                {"line": start + i, "text": text}
                for i, text in enumerate(body_lines)
                if set(tokenize(text)) & set(terms)
            ]
            hits.append(Hit(path, start, end, matched, -rank))
        return hits

    def _run(self, fts: str, limit: int) -> list[tuple[str, int, int, str, float]]:
        cur = self.conn.execute(
            """
            SELECT f.path, c.start_line, c.end_line, c.body, bm25(chunks_fts) AS rank
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.rowid
            JOIN files f ON f.id = c.file_id
            WHERE chunks_fts MATCH ?
            ORDER BY rank, f.path, c.start_line
            LIMIT ?
            """,
            (fts, limit),
        )
        return [(r[0], r[1], r[2], r[3], r[4]) for r in cur.fetchall()]
