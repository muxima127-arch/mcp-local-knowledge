from __future__ import annotations

import os
from pathlib import Path

import pytest

from mcp_local_knowledge.index import KnowledgeIndex
from mcp_local_knowledge.paths import PathRefusedError, safe_resolve

symlinks = pytest.mark.skipif(not hasattr(os, "symlink"), reason="symlinks unavailable")


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    d = tmp_path / "outside"
    d.mkdir()
    (d / "secret.md").write_text("TOPSECRET payload\n")
    (d / "secret.txt").write_text("TOPSECRET payload\n")
    return d


def test_relative_file_inside_is_allowed(root: Path) -> None:
    assert safe_resolve(root, "a.md") == root / "a.md"
    assert safe_resolve(root, "sub/b.txt") == root / "sub" / "b.txt"


@pytest.mark.parametrize("bad", ["../outside/secret.md", "sub/../../outside/secret.md", ""])
def test_dotdot_and_empty_are_refused(root: Path, outside: Path, bad: str) -> None:
    with pytest.raises(PathRefusedError):
        safe_resolve(root, bad)


def test_absolute_path_outside_is_refused(root: Path, outside: Path) -> None:
    with pytest.raises(PathRefusedError):
        safe_resolve(root, str(outside / "secret.md"))


def test_absolute_path_inside_is_allowed(root: Path) -> None:
    assert safe_resolve(root, str(root / "a.md")) == root / "a.md"


def test_null_byte_and_wrong_extension_refused(root: Path) -> None:
    (root / "x.py").write_text("print(1)\n")
    with pytest.raises(PathRefusedError):
        safe_resolve(root, "a.md\x00.txt")
    with pytest.raises(PathRefusedError):
        safe_resolve(root, "x.py")


def test_directory_is_refused(root: Path) -> None:
    with pytest.raises(PathRefusedError):
        safe_resolve(root, "sub")


@symlinks
def test_file_symlink_escaping_root_is_refused(root: Path, outside: Path) -> None:
    (root / "link.md").symlink_to(outside / "secret.md")
    with pytest.raises(PathRefusedError):
        safe_resolve(root, "link.md")


@symlinks
def test_directory_symlink_escaping_root_is_refused(root: Path, outside: Path) -> None:
    (root / "linkdir").symlink_to(outside, target_is_directory=True)
    with pytest.raises(PathRefusedError):
        safe_resolve(root, "linkdir/secret.md")


@symlinks
def test_symlink_inside_root_is_allowed(root: Path) -> None:
    (root / "alias.md").symlink_to(root / "a.md")
    assert safe_resolve(root, "alias.md") == root / "a.md"


@symlinks
def test_indexer_never_indexes_escaping_symlinks(root: Path, outside: Path, tmp_path: Path) -> None:
    (root / "link.md").symlink_to(outside / "secret.md")
    (root / "linkdir").symlink_to(outside, target_is_directory=True)
    (root / "dangling.md").symlink_to(outside / "missing.md")
    idx = KnowledgeIndex(root, tmp_path / "i.sqlite")
    try:
        report = idx.reindex()
        assert idx.search("TOPSECRET") == []
        refused = {r["path"]: r["reason"] for r in report.refused}
        assert "escapes" in refused["link.md"]
        assert "escapes" in refused["linkdir"]
        assert "broken" in refused["dangling.md"] or "unresolvable" in refused["dangling.md"]
    finally:
        idx.close()


@symlinks
def test_symlink_swapped_in_after_indexing_is_dropped_on_reindex(
    root: Path, outside: Path, index: KnowledgeIndex
) -> None:
    assert index.search("Alpha") != []
    (root / "a.md").unlink()
    (root / "a.md").symlink_to(outside / "secret.md")
    report = index.reindex()
    assert "a.md" in report.removed
    assert index.search("TOPSECRET") == []
