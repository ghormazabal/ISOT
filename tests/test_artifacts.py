"""Insumos que caducan y YAML de configuración del clúster."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from isot.artifacts import cluster_config_files, parse_artifacts, read_repo_file
from isot.deployments import load_deployments
from isot.ficha import cluster_ops
from isot.paths import tool_root
from isot.rules.evaluate import evaluate
from isot.web import create_app

from tests.conftest import seed_mini_repo, write_yaml

SHOWCASE = tool_root() / "examples" / "showcase-repo"


def test_parse_artifacts_reads_metadata_only() -> None:
    items, errors = parse_artifacts(
        [
            {
                "id": "rke2-server-ca",
                "kind": "ca",
                "expires_on": "2028-06-01",
                "renew_before_days": 90,
                "rotation": "rke2",
                "used_by": ["baseline"],
            }
        ]
    )
    assert errors == []
    assert items[0].id == "rke2-server-ca"
    payload = items[0].to_dict(as_of=date(2026, 12, 27))
    assert payload["state"] == "ok"
    assert payload["days_left"] > 90


def test_art_001_expired_and_missing_date(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    cluster = root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml"
    data = {
        "cluster_name": "k8s-prod",
        "kind": "kubernetes",
        "artifacts": [
            {"id": "old-ca", "kind": "ca", "expires_on": "2020-01-01"},
            {"id": "no-date", "kind": "certificate"},
        ],
    }
    write_yaml(cluster, data)
    findings = [item for item in evaluate(root, as_of=date(2026, 12, 27)) if item.id == "ART-001"]
    messages = " ".join(item.message for item in findings)
    assert "old-ca" in messages and "caducó" in messages
    assert "no-date" in messages and "expires_on" in messages


def test_art_002_missing_file_and_unknown_component(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(
        root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml",
        {
            "cluster_name": "k8s-prod",
            "kind": "kubernetes",
            "artifacts": [
                {
                    "id": "api-cert",
                    "kind": "certificate",
                    "expires_on": "2028-01-01",
                    "used_by": ["fantasma"],
                }
            ],
        },
    )
    (root / "deployments").mkdir()
    write_yaml(
        root / "deployments" / "k8s-prod.yaml",
        {
            "id": "k8s-prod",
            "site": "site-a",
            "cluster": "k8s-prod",
            "components": [
                {
                    "id": "baseline",
                    "tool": "ansible",
                    "phase": "bootstrap",
                    "files": ["no-esta.yaml"],
                }
            ],
        },
    )
    findings = [item for item in evaluate(root) if item.id == "ART-002"]
    messages = " ".join(item.message for item in findings)
    assert "fantasma" in messages
    assert "no-esta.yaml" in messages


def test_showcase_cluster_maps_artifacts_and_config_yaml() -> None:
    ops = cluster_ops(SHOWCASE, "core1", "core1-platform")
    ids = {item["id"] for item in ops["artifacts"]}
    assert "rke2-server-ca" in ids
    assert all(item["state"] == "ok" for item in ops["artifacts"])
    paths = {item["path"] for item in ops["config_files"]}
    assert "sites/core1/clusters/core1-platform.yaml" in paths
    assert "deployments/core1-platform.yaml" in paths
    assert "cluster-templates/platform/values/platform.yaml" in paths
    assert "layers/operacion/values-core1-platform.yaml" in paths
    platform = next(item for item in ops["deployment"]["ordered"] if item["id"] == "platform-chart")
    assert "cluster-templates/platform/values/platform.yaml" in platform["files"]


def test_read_repo_file_blocks_certificates(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    (root / "hidden.pem").write_text("not-a-real-cert\n", encoding="utf-8")
    try:
        read_repo_file(root, "hidden.pem")
        raise AssertionError("debía rechazar el PEM")
    except PermissionError:
        pass
    payload = read_repo_file(root, "sites/site-a/clusters/k8s-prod.yaml")
    assert "cluster_name" in payload["text"]


def test_api_file_and_cluster_artifacts() -> None:
    client = TestClient(create_app(SHOWCASE))
    cluster = client.get("/api/sites/core1/clusters/core1-platform")
    assert cluster.status_code == 200
    body = cluster.json()
    assert any(item["id"] == "rke2-server-ca" for item in body["artifacts"])
    assert any(item["path"] == "deployments/core1-platform.yaml" for item in body["config_files"])
    text = client.get("/api/file", params={"path": "deployments/core1-platform.yaml"})
    assert text.status_code == 200
    assert "platform-chart" in text.json()["text"]
    blocked = client.get("/api/file", params={"path": "../etc/passwd"})
    assert blocked.status_code == 400


def test_demo_cluster_without_artifacts_stays_empty(repo_root) -> None:
    ops = cluster_ops(repo_root, "site1", "site1-manager")
    assert ops["artifacts"] == []
    assert any(item["role"] == "cluster" for item in ops["config_files"])
    cfg = load_deployments(SHOWCASE)
    assert cfg.deployments
    files = cluster_config_files(
        SHOWCASE,
        "edge2",
        "edge2-edge",
        {"template_ref": "edge-hosted"},
        cfg.for_scope("edge2", "edge2-edge"),
    )
    assert any(item["path"].endswith("values/edge.yaml") for item in files)
