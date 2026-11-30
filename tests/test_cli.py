from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_local_knowledge.cli import main


def test_index_then_search_prints_json(
    root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "cli.sqlite")
    assert main(["--root", str(root), "--db", db, "index"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert sorted(report["added"]) == ["a.md", "sub/b.txt"]
    assert report["files"] == 2

    assert main(["--root", str(root), "--db", db, "search", "backups", "--limit", "1"]) == 0
    hits = json.loads(capsys.readouterr().out)
    assert [(h["file"], h["start_line"]) for h in hits] == [("sub/b.txt", 1)]


def test_root_from_environment(
    root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCP_LOCAL_KNOWLEDGE_ROOT", str(root))
    monkeypatch.setenv("MCP_LOCAL_KNOWLEDGE_DB", str(tmp_path / "env.sqlite"))
    assert main(["search", "thursday"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["file"] == "a.md"


def test_no_root_is_an_error(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MCP_LOCAL_KNOWLEDGE_ROOT", raising=False)
    assert main(["index"]) == 2
    assert "--root" in capsys.readouterr().err


def test_root_that_is_a_file_is_an_error(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--root", str(root / "a.md"), "index"]) == 2
    assert "error" in capsys.readouterr().err
