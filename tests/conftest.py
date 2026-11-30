from __future__ import annotations

from pathlib import Path

import pytest

from mcp_local_knowledge.index import KnowledgeIndex


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "notes"
    r.mkdir()
    (r / "a.md").write_text(
        "# Alpha\n\nThe deploy runs on Thursday.\nIt needs one review.\n\nSecond paragraph here.\n"
    )
    (r / "sub").mkdir()
    (r / "sub" / "b.txt").write_text("Backups are nightly.\nRestore drills are quarterly.\n")
    return r.resolve()


@pytest.fixture
def index(root: Path, tmp_path: Path):
    idx = KnowledgeIndex(root, tmp_path / "db" / "idx.sqlite")
    idx.reindex()
    yield idx
    idx.close()
