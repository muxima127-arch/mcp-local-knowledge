from __future__ import annotations

import os
import time
from pathlib import Path

from mcp_local_knowledge.index import KnowledgeIndex, chunk_lines


def test_search_returns_file_and_line_numbers(index: KnowledgeIndex) -> None:
    hits = index.search("deploy Thursday")
    assert len(hits) == 1
    hit = hits[0]
    assert hit.file == "a.md"
    assert (hit.start_line, hit.end_line) == (3, 4)
    assert hit.matched_lines == [{"line": 3, "text": "The deploy runs on Thursday."}]


def test_nested_file_uses_relative_posix_path(index: KnowledgeIndex) -> None:
    hits = index.search("restore")
    assert [h.file for h in hits] == ["sub/b.txt"]
    assert hits[0].matched_lines[0]["line"] == 2


def test_no_match_and_empty_query_return_nothing(index: KnowledgeIndex) -> None:
    assert index.search("zebra") == []
    assert index.search("   ") == []
    assert index.search('"" ** --') == []


def test_query_with_fts_syntax_does_not_crash(index: KnowledgeIndex) -> None:
    assert index.search('deploy" OR NEAR(') != []


def test_or_fallback_when_terms_never_cooccur(index: KnowledgeIndex) -> None:
    hits = index.search("thursday nightly")
    assert {h.file for h in hits} == {"a.md", "sub/b.txt"}


def test_accent_insensitive(root: Path, index: KnowledgeIndex) -> None:
    (root / "pt.md").write_text("A reunião é na quinta-feira.\n", encoding="utf-8")
    index.reindex()
    assert index.search("reuniao")[0].file == "pt.md"


def test_empty_file_and_crlf(root: Path, index: KnowledgeIndex) -> None:
    (root / "empty.txt").write_text("")
    (root / "win.txt").write_bytes(b"first line\r\nneedle here\r\n")
    report = index.reindex()
    assert sorted(report.added) == ["empty.txt", "win.txt"]
    hit = index.search("needle")[0]
    assert hit.matched_lines == [{"line": 2, "text": "needle here"}]


def test_long_paragraph_is_split_with_correct_numbers() -> None:
    lines = [f"line {i}" for i in range(1, 46)]
    chunks = chunk_lines(lines)
    assert [(s, e) for s, e, _ in chunks] == [(1, 20), (21, 40), (41, 45)]


def test_reindex_detects_edit_add_and_delete(root: Path, index: KnowledgeIndex) -> None:
    assert index.search("kubernetes") == []
    a = root / "a.md"
    a.write_text(a.read_text() + "\nWe moved to kubernetes last month.\n")
    st = a.stat()
    os.utime(a, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    (root / "new.md").write_text("Brand new file about kubernetes.\n")
    (root / "sub" / "b.txt").unlink()

    report = index.reindex()
    assert report.updated == ["a.md"]
    assert report.added == ["new.md"]
    assert report.removed == ["sub/b.txt"]
    assert {h.file for h in index.search("kubernetes")} == {"a.md", "new.md"}
    assert index.search("restore") == []


def test_reindex_skips_unchanged(index: KnowledgeIndex) -> None:
    report = index.reindex()
    assert report.unchanged == 2
    assert not (report.added or report.updated or report.removed)


def test_touch_without_content_change_is_not_reindexed(root: Path, index: KnowledgeIndex) -> None:
    a = root / "a.md"
    time.sleep(0.01)
    os.utime(a, None)
    report = index.reindex()
    assert report.updated == []
    assert report.unchanged == 2


def test_hidden_and_other_extensions_are_ignored(root: Path, index: KnowledgeIndex) -> None:
    (root / ".secret.md").write_text("hidden token\n")
    (root / "data.csv").write_text("hidden,token\n")
    (root / ".git").mkdir()
    (root / ".git" / "n.md").write_text("hidden token\n")
    index.reindex()
    assert index.search("token") == []
