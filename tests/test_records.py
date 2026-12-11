"""Evidencias (EVI-001) y procedimientos (PROC-001)."""

from __future__ import annotations

from pathlib import Path

from isot.rules.evaluate import evaluate

from tests.conftest import seed_mini_repo, write_yaml


def _of(root: Path, rule_id: str) -> list:
    return [item for item in evaluate(root) if item.id == rule_id]


def test_evidence_pointer_outside_the_repo_is_quiet(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    write_yaml(
        root / "evidence" / "index.yaml",
        {
            "version": 1,
            "runs": [
                {
                    "id": "run-1",
                    "commit": "0123456789abcdef",
                    "date": "2026-12-01",
                    "tool": "audit-runner",
                    "report": "https://reports.example.invalid/run-1",
                    "result": "pass",
                    "site": "site-a",
                }
            ],
        },
    )
    assert _of(root, "EVI-001") == []


def test_evidence_inside_the_repo_and_a_broken_index(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    write_yaml(
        root / "evidence" / "index.yaml",
        {
            "version": 1,
            "runs": [
                {
                    "id": "run-1",
                    "date": "2026-12-01",
                    "tool": "audit-runner",
                    "report": "evidence/audit.html",
                    "result": "fail",
                }
            ],
        },
    )
    warnings = _of(root, "EVI-001")
    assert warnings and warnings[0].severity == "warning"
    assert "dentro del repo" in warnings[0].message
    (root / "evidence" / "index.yaml").write_text("runs: no-es-una-lista\n", encoding="utf-8")
    # YAML válido pero runs no es una lista: error de formato.
    write_yaml(root / "evidence" / "index.yaml", {"runs": "no"})
    assert any(item.severity == "error" for item in _of(root, "EVI-001"))


def test_procedure_refs_are_checked(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    write_yaml(
        root / "deployments" / "k8s-prod.yaml",
        {
            "version": 1,
            "id": "k8s-prod",
            "site": "site-a",
            "cluster": "k8s-prod",
            "phases": [{"id": "day-1"}],
            "components": [{"id": "apps", "tool": "helm", "phase": "day-1", "version": "1.2.3", "release": "cluster"}],
        },
    )
    write_yaml(
        root / "procedures" / "day1.yaml",
        {
            "id": "day1",
            "site": "site-a",
            "cluster": "k8s-prod",
            "phase": "day-1",
            "deployment": "k8s-prod",
            "steps": [{"id": "apply", "title": "Aplicar", "components": ["apps"], "postchecks": ["listo"]}],
        },
    )
    assert _of(root, "PROC-001") == []
    write_yaml(
        root / "procedures" / "day1.yaml",
        {
            "id": "day1",
            "site": "site-a",
            "cluster": "no-existe",
            "deployment": "k8s-prod",
            "steps": [{"id": "apply", "title": "Aplicar", "components": ["ausente"]}],
        },
    )
    messages = [item.message for item in _of(root, "PROC-001")]
    assert any("no-existe" in message for message in messages)
    assert any("ausente" in message for message in messages)
