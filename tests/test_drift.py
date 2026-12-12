"""Deriva ampliada: clasificación de archivos y estado observado (DRIFT-OBS-001)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from isot import drift
from isot.drift import classify_files, declared_values, diff_values, drift_report, observed_diffs
from isot.indexer import write_indexes
from isot.layers import LAYERS_FILE
from isot.rules.evaluate import evaluate
from isot.web import create_app

from tests.conftest import seed_mini_repo, write_yaml

TEMPLATE = """\
id: hosts-file
version: 1
scope: site
outputs:
  - template: hosts.txt.j2
    mode: single
    path: hosts.txt
"""
JINJA = "{% for device in devices %}{{ device.hostname }}\n{% endfor %}"
DEFAULTS = {"customValues": {"replicas": 2, "ingress": {"enabled": True}}}


def _seed_renders(root: Path) -> Path:
    (root / "manifest-templates" / "hosts-file").mkdir(parents=True, exist_ok=True)
    (root / "manifest-templates" / "hosts-file" / "template.yaml").write_text(TEMPLATE, encoding="utf-8")
    (root / "manifest-templates" / "hosts-file" / "hosts.txt.j2").write_text(JINJA, encoding="utf-8")
    write_yaml(
        root / "renders.yaml",
        {
            "version": 1,
            "target_dir": "rendered",
            "instances": [{"id": "hosts-site-a", "template": "hosts-file", "site": "site-a", "dir": "site-a"}],
        },
    )
    return root


def _apply_renders(root: Path) -> None:
    from isot.renders import RenderService

    service = RenderService(root)
    plan = service.apply_plan()
    for rel, content in plan["writes"].items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


# --- clasificación de archivos ----------------------------------------------------


def test_classify_marks_rendered_files_as_managed(tmp_path: Path) -> None:
    root = _seed_renders(seed_mini_repo(tmp_path))
    _apply_renders(root)
    report = classify_files(root)
    hosts = next(row for row in report["files"] if row["path"].endswith("hosts.txt"))
    assert hosts["status"] == "managed"
    assert hosts["instance"] == "hosts-site-a"
    assert report["counts"]["drifted"] == 0


def test_classify_still_marks_managed_when_the_repo_is_inside_the_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Escribir dentro de la instalación sigue prohibido; clasificar no."""
    root = _seed_renders(seed_mini_repo(tmp_path / "data"))
    _apply_renders(root)
    monkeypatch.setattr("isot.renders.tool_root", lambda: tmp_path)
    report = classify_files(root)
    hosts = next(row for row in report["files"] if row["path"].endswith("hosts.txt"))
    assert hosts["status"] == "managed"
    assert report["counts"]["drifted"] == 0
    assert report["errors"] == []
    from isot.renders import RenderError, RenderService

    with pytest.raises(RenderError, match="instalación de ISoT"):
        RenderService(root).apply_plan()


def test_classify_marks_an_edited_output_as_drifted(tmp_path: Path) -> None:
    root = _seed_renders(seed_mini_repo(tmp_path))
    _apply_renders(root)
    target = next(root.rglob("hosts.txt"))
    target.write_text("editado a mano\n", encoding="utf-8")
    report = classify_files(root)
    assert next(row for row in report["files"] if row["path"].endswith("hosts.txt"))["status"] == "drifted"
    assert report["counts"]["drifted"] == 1


def test_classify_marks_files_without_a_render_as_manual(tmp_path: Path) -> None:
    root = _seed_renders(seed_mini_repo(tmp_path))
    _apply_renders(root)
    (root / "rendered" / "site-a" / "parche.yaml").write_text("kind: ConfigMap\n", encoding="utf-8")
    report = classify_files(root)
    row = next(row for row in report["files"] if row["path"].endswith("parche.yaml"))
    assert row["status"] == "manual" and row["instance"] is None


def test_classify_marks_a_render_never_written_as_missing(tmp_path: Path) -> None:
    root = _seed_renders(seed_mini_repo(tmp_path))
    report = classify_files(root)
    assert next(row for row in report["files"] if row["path"].endswith("hosts.txt"))["status"] == "missing"


def test_classify_covers_the_layer_folders(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(root / "layers" / "operacion" / "manifests" / "nad.yaml", {"kind": "NetworkAttachmentDefinition"})
    write_yaml(
        root / LAYERS_FILE,
        {
            "version": 1,
            "layers": [
                {
                    "id": "operacion",
                    "path": "layers/operacion",
                    "site": "site-a",
                    "sources": [{"id": "manifests", "dialect": "k8s", "path": "manifests"}],
                }
            ],
        },
    )
    report = classify_files(root)
    row = next(row for row in report["files"] if row["path"].endswith("nad.yaml"))
    assert row["status"] == "manual" and row["layer"] == "operacion"


def test_classify_on_a_repo_without_renders_or_layers(tmp_path: Path) -> None:
    report = classify_files(seed_mini_repo(tmp_path))
    assert report["files"] == []
    assert report["counts"] == {"managed": 0, "drifted": 0, "manual": 0, "missing": 0}


# --- declarado vs observado --------------------------------------------------------


def _seed_observed(root: Path, observed: dict, *, declare: bool = True, replace: bool = False) -> Path:
    write_yaml(
        root / "cluster-templates" / "rke2-lab" / "template.yaml",
        {
            "template_name": "rke2-lab",
            "charts": [
                {
                    "name": "cluster",
                    "chart": "rke2-lab",
                    "version": "1.0.0",
                    "values_ref": "values/cluster.yaml",
                    **({"values_strategy": "replace"} if replace else {}),
                }
            ],
        },
    )
    write_yaml(root / "cluster-templates" / "rke2-lab" / "values" / "cluster.yaml", DEFAULTS)
    cluster_path = root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml"
    cluster = yaml.safe_load(cluster_path.read_text(encoding="utf-8"))
    cluster["values_overrides"] = [{"release": "cluster", "values_inline": {"customValues": {"replicas": 3}}}]
    write_yaml(cluster_path, cluster)
    write_yaml(root / "observed" / "site-a" / "k8s-prod" / "cluster.yaml", observed)
    if declare:
        write_yaml(
            root / LAYERS_FILE,
            {
                "version": 1,
                "observed": [
                    {
                        "id": "k8s-prod-live",
                        "path": "observed/site-a/k8s-prod/cluster.yaml",
                        "site": "site-a",
                        "cluster": "k8s-prod",
                        "release": "cluster",
                    }
                ],
            },
        )
    return root


def test_declared_values_respects_the_strategy(tmp_path: Path) -> None:
    root = _seed_observed(seed_mini_repo(tmp_path), {}, replace=True)
    values, error = declared_values(root, "site-a", "k8s-prod", "cluster")
    assert error is None
    assert values == {"customValues": {"replicas": 3}}
    merged = _seed_observed(seed_mini_repo(tmp_path / "merge"), {})
    values, _error = declared_values(merged, "site-a", "k8s-prod", "cluster")
    assert values["customValues"] == {"replicas": 3, "ingress": {"enabled": True}}


def test_declared_values_reports_a_missing_cluster(tmp_path: Path) -> None:
    values, error = declared_values(seed_mini_repo(tmp_path), "site-a", "fantasma", None)
    assert values is None and "no existe el clúster" in error


def test_diff_values_by_key_path() -> None:
    rows = {row["path"]: row for row in diff_values({"a": 1, "b": 2}, {"a": 9, "c": 3})}
    assert rows["a"]["status"] == "changed" and rows["a"]["observed"] == 9
    assert rows["b"]["status"] == "missing"
    assert rows["c"]["status"] == "extra"
    assert diff_values({"a": 1}, {"a": 1}) == []


def test_observed_capture_is_discovered_by_convention(tmp_path: Path) -> None:
    root = _seed_observed(seed_mini_repo(tmp_path), {"customValues": {"replicas": 3, "ingress": {"enabled": True}}}, declare=False)
    results = observed_diffs(root)
    assert len(results) == 1
    assert results[0]["discovered"] is True
    assert results[0]["differences"] == []


def test_observed_capture_reports_the_live_edit(tmp_path: Path) -> None:
    root = _seed_observed(
        seed_mini_repo(tmp_path), {"customValues": {"replicas": 7, "ingress": {"enabled": True}}}
    )
    rows = observed_diffs(root)[0]["differences"]
    assert {"path": "customValues.replicas", "status": "changed", "declared": 3, "observed": 7} in rows


def test_drift_obs_001_fires_only_with_a_capture(tmp_path: Path) -> None:
    plain = seed_mini_repo(tmp_path / "plain")
    assert [item for item in evaluate(plain) if item.id == "DRIFT-OBS-001"] == []
    root = _seed_observed(seed_mini_repo(tmp_path / "live"), {"customValues": {"replicas": 7}})
    findings = [item for item in evaluate(root) if item.id == "DRIFT-OBS-001"]
    assert len(findings) == 1
    assert findings[0].severity == "warning"
    assert findings[0].site == "site-a" and findings[0].cluster == "k8s-prod"
    assert "customValues.replicas" in findings[0].message


def test_drift_obs_001_quiet_when_observed_matches(tmp_path: Path) -> None:
    root = _seed_observed(seed_mini_repo(tmp_path), {"customValues": {"replicas": 3, "ingress": {"enabled": True}}})
    assert [item for item in evaluate(root) if item.id == "DRIFT-OBS-001"] == []


def test_demo_repo_has_no_observed_findings(repo_root: Path) -> None:
    assert [item for item in evaluate(repo_root) if item.id == "DRIFT-OBS-001"] == []


# --- informe, CLI y API -------------------------------------------------------------


def test_drift_report_joins_files_and_captures(tmp_path: Path) -> None:
    root = _seed_observed(_seed_renders(seed_mini_repo(tmp_path)), {"customValues": {"replicas": 7}})
    _apply_renders(root)
    report = drift_report(root)
    assert report["counts"]["managed"] >= 1
    assert report["observed_counts"] == {"captures": 1, "with_differences": 1, "errors": 0}


def test_cli_drift_exits_1_with_drift(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _seed_observed(_seed_renders(seed_mini_repo(tmp_path)), {"customValues": {"replicas": 7}})
    _apply_renders(root)
    next(root.rglob("hosts.txt")).write_text("a mano\n", encoding="utf-8")
    assert drift.main(["--repo", str(root)]) == 1
    out = capsys.readouterr().out
    assert "1 desfasado(s)" in out
    assert "customValues.replicas" in out


def test_cli_drift_filters_by_status(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _seed_renders(seed_mini_repo(tmp_path))
    _apply_renders(root)
    (root / "rendered" / "site-a" / "parche.yaml").write_text("kind: ConfigMap\n", encoding="utf-8")
    assert drift.main(["--repo", str(root), "--status", "manual"]) == 0
    out = capsys.readouterr().out
    assert "parche.yaml" in out and "hosts.txt" not in out


def test_api_exposes_the_drift_report(tmp_path: Path) -> None:
    root = _seed_observed(_seed_renders(seed_mini_repo(tmp_path)), {"customValues": {"replicas": 7}})
    _apply_renders(root)
    write_indexes(root)
    response = TestClient(create_app(root)).get("/api/renders/drift")
    assert response.status_code == 200
    payload = response.json()
    assert payload["counts"]["managed"] >= 1
    assert payload["observed"][0]["counts"]["changed"] == 1
