"""Aceptación del ejemplo ficticio de dos sitios (core1 y edge2)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from isot.deployments import deployments_report
from isot.drift import drift_report
from isot.indexer import check_index
from isot.paths import tool_root
from isot.rules.evaluate import evaluate
from isot.schemas import schema_issues
from isot.validator import validate

REPO = tool_root() / "examples" / "showcase-repo"
EXPECTED = {"ING-GAP-001", "DRIFT-OBS-001"}
# Estos avisos no deben aparecer: el ejemplo los deja en cero a propósito.
QUIET = {
    "XREF-001",
    "K8S-VAL-001",
    "CLONE-001",
    "DEP-001",
    "DEP-002",
    "DEP-003",
    "DEP-004",
    "FAB-001",
    "FAB-002",
    "FAB-003",
    "HARD-001",
    "PROC-001",
    "HYG-001",
    "EVI-001",
    "LIFE-001",
    "ING-REF-001",
}
PHASE_RANK = {"bootstrap": 0, "day-1": 1, "day-2": 2, "cutover": 3}


def test_showcase_example_matches_the_intentional_findings() -> None:
    findings = evaluate(REPO)
    errors = [item for item in findings if item.severity == "error"]
    assert errors == [], [f"{item.id}: {item.message}" for item in errors]
    by_id: dict[str, list[str]] = {}
    for item in findings:
        by_id.setdefault(item.id, []).append(item.message)
    assert set(by_id) == EXPECTED
    assert QUIET.isdisjoint(by_id)
    assert any("customValues.replicas" in message for message in by_id["DRIFT-OBS-001"])
    assert any("GAP-002" in message for message in by_id["ING-GAP-001"])
    assert any("GAP-001" in message for message in by_id["ING-GAP-001"])
    assert any("GAP-004" in message for message in by_id["ING-GAP-001"])
    assert schema_issues(REPO) == []
    assert validate(REPO) == 0
    ok, problems = check_index(REPO)
    assert ok, problems


def test_showcase_drift_is_managed_except_the_observed_capture() -> None:
    report = drift_report(REPO)
    assert report["errors"] == []
    assert report["counts"]["managed"] > 0
    assert report["counts"]["drifted"] == 0
    assert report["counts"]["missing"] == 0
    assert report["counts"]["manual"] > 0
    assert report["observed_counts"]["with_differences"] == 1
    diffs = report["observed"][0]["differences"]
    assert len(diffs) == 1
    assert diffs[0]["path"] == "customValues.replicas"
    assert diffs[0]["declared"] == 1
    assert diffs[0]["observed"] == 3


def test_showcase_deployments_apply_in_phase_order() -> None:
    report = deployments_report(REPO)
    assert report["errors"] == []
    ids = {item["id"] for item in report["deployments"]}
    assert ids == {"core1-platform", "core1-apps", "edge2-edge"}
    platform = next(item for item in report["deployments"] if item["id"] == "core1-platform")
    assert {row["tool"] for row in platform["ordered"]} == {"ansible", "helm", "gitops", "kubectl"}
    for item in report["deployments"]:
        assert item["phase_order"] == ["bootstrap", "day-1", "day-2", "cutover"]
        assert item["cycles"] == []
        ordered = item["ordered"]
        names = [row["id"] for row in ordered]
        for index, row in enumerate(ordered):
            for dep in row["depends_on"]:
                assert names.index(dep) < index
            if index:
                assert PHASE_RANK[row["phase"]] >= PHASE_RANK[ordered[index - 1]["phase"]]


def test_api_loads_the_showcase_repo() -> None:
    from isot.web import create_app

    client = TestClient(create_app(REPO))
    findings = client.get("/api/findings")
    assert findings.status_code == 200
    body = findings.json()
    assert body["counts"]["error"] == 0
    assert EXPECTED <= {item["id"] for item in body["findings"]}
    drift = client.get("/api/renders/drift")
    assert drift.status_code == 200
    files = drift.json()["files"]
    assert any(row["status"] == "managed" for row in files)
    assert not any(row["status"] == "drifted" for row in files)
    sites = client.get("/api/sites")
    assert sites.status_code == 200
    site_ids = {item["id"] for item in sites.json()}
    assert {"core1", "edge2"} <= site_ids
    for site, names in (
        ("core1", {"core1-platform", "core1-apps", "core1-storage"}),
        ("edge2", {"edge2-edge"}),
    ):
        response = client.get(f"/api/sites/{site}/clusters")
        assert response.status_code == 200, response.text
        assert names <= {item.get("cluster_name") or item.get("name") or item.get("id") for item in response.json()}
    renders = client.get("/api/renders")
    assert renders.status_code == 200
    dashboard = renders.json()
    assert dashboard["instances"]["error"] == 0
    assert dashboard["instances"]["ok"] > 0
    templates = client.get("/api/renders/templates")
    assert templates.status_code == 200
    usage = {item["id"]: item["instances"] for item in templates.json()}
    for template_id in (
        "netplan-node",
        "netplan-per-interface",
        "multus-nad",
        "metallb-pools",
        "core-namespaces",
        "helm-values-effective",
        "fleet-managedchart",
        "gitops-bundle",
        "ansible-inventory",
        "containerd-registries",
        "storage-class",
        "node-config",
        "apply-checklist",
        "fabric-switch",
    ):
        assert usage.get(template_id, 0) > 0
