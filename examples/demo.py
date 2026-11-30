"""End-to-end demo: index the sample docs, search, edit a file, reindex, try to escape.

Run from the repo root:  python examples/demo.py
Works on a temporary copy, so the bundled sample docs are never modified.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from mcp_local_knowledge.index import KnowledgeIndex
from mcp_local_knowledge.paths import PathRefusedError, resolve_root, safe_resolve

SAMPLE = Path(__file__).resolve().parent / "sample_docs"


def show(title: str, data: object) -> None:
    print(f"\n== {title}")
    print(json.dumps(data, indent=2, ensure_ascii=False))


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        notes = tmp_path / "notes"
        shutil.copytree(SAMPLE, notes)
        root = resolve_root(notes)
        index = KnowledgeIndex(root, tmp_path / "index.sqlite")
        try:
            show("1. first index", {**index.reindex().as_dict(), **index.stats()})
            show("2. search 'rollback'", [h.as_dict() for h in index.search("rollback")])
            before = [h.as_dict() for h in index.search("kubernetes")]
            show("3. search 'kubernetes' (no hits yet)", before)

            target = root / "onboarding.md"
            target.write_text(target.read_text() + "\nWe now deploy to kubernetes clusters.\n")
            show("4. reindex after editing onboarding.md", index.reindex().as_dict())
            show("5. search 'kubernetes' again", [h.as_dict() for h in index.search("kubernetes")])

            outside = tmp_path / "outside-secret.md"
            outside.write_text("TOPSECRET\n")
            (root / "evil-link.md").symlink_to(outside)
            show("6. reindex with an escaping symlink", index.reindex().as_dict())
            for attempt in ("../outside-secret.md", "evil-link.md", str(outside)):
                try:
                    safe_resolve(root, attempt)
                    verdict = "ALLOWED (bug)"
                except PathRefusedError as exc:
                    verdict = f"refused: {exc}"
                label = "<absolute path outside root>" if attempt == str(outside) else attempt
                print(f"read {label!r:32} -> {verdict}")
        finally:
            index.close()


if __name__ == "__main__":
    main()
