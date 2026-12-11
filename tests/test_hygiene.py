"""Higiene del repo de datos: .gitignore de scaffold y HYG-001."""

from __future__ import annotations

from pathlib import Path

from isot import bootstrap
from isot.hygiene import blocked_reason, hygiene_hits
from isot.rules.evaluate import evaluate

from tests.conftest import git_init_and_commit, seed_mini_repo


def test_scaffold_gitignore_covers_artifacts(tmp_path: Path) -> None:
    target = Path(bootstrap.scaffold(tmp_path / "nuevo", commit=False)["path"])
    text = (target / ".gitignore").read_text(encoding="utf-8")
    for token in ("*.bak", "*.orig", "backups/", "evidence/*", "!evidence/index.yaml", "reports/", "*.html", "*.key", "*.crt", "*.csr", "*.p12", "*.pem", "kubeconfig*", ".cache/"):
        assert token in text, token
    assert blocked_reason("evidence/index.yaml") is None
    assert blocked_reason("evidence/index.yml") is None
    assert blocked_reason("evidence/report.html")
    assert blocked_reason("backups/old.yaml")
    assert blocked_reason("notes.bak")
    assert blocked_reason("lab.key")
    assert blocked_reason("kubeconfig-lab1")
    assert blocked_reason("sites/lab1/topology/index.yaml") is None


def test_hyg_001_flags_versioned_artifacts_only(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    (root / "secrets").mkdir()
    (root / "secrets" / "lab.pem").write_text("not-a-real-key\n", encoding="utf-8")
    (root / "evidence").mkdir()
    (root / "evidence" / "index.yaml").write_text("version: 1\nruns: []\n", encoding="utf-8")
    (root / "evidence" / "audit.html").write_text("<html></html>\n", encoding="utf-8")
    (root / "local.bak").write_text("x\n", encoding="utf-8")
    assert hygiene_hits(root) == []  # todavía no está en git
    git_init_and_commit(root, "base")
    # El commit incluyó los artefactos porque aún no había .gitignore que los dejara fuera.
    hits = {path: reason for path, reason in hygiene_hits(root)}
    assert "secrets/lab.pem" in hits
    assert "evidence/audit.html" in hits
    assert "local.bak" in hits
    assert "evidence/index.yaml" not in hits
    messages = [item.message for item in evaluate(root) if item.id == "HYG-001"]
    assert messages
    assert all(item.severity == "error" for item in evaluate(root) if item.id == "HYG-001")
