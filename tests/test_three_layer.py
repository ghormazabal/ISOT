"""Aceptación del ejemplo ficticio de tres capas (lab1)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from isot.drift import drift_report
from isot.indexer import check_index
from isot.paths import tool_root
from isot.rules.evaluate import evaluate
from isot.schemas import schema_issues
from isot.validator import collect_issues, validate
from isot.web import create_app

REPO = tool_root() / "examples" / "three-layer-repo"
EXPECTED = {"XREF-001", "K8S-VAL-001", "DRIFT-OBS-001", "CLONE-001"}


def test_three_layer_example_shows_the_intentional_findings() -> None:
    findings = evaluate(REPO)
    errors = [item for item in findings if item.severity == "error"]
    assert errors == [], [f"{item.id}: {item.message}" for item in errors]
    by_id: dict[str, list[str]] = {}
    for item in findings:
        by_id.setdefault(item.id, []).append(item.message)
    missing = EXPECTED - set(by_id)
    assert not missing, missing
    assert any("10.0.8.99" in message for message in by_id["XREF-001"])
    assert any("customValues" in message for message in by_id["K8S-VAL-001"])
    assert any("lab1-apps-live" in message or "replicas" in message for message in by_id["DRIFT-OBS-001"])
    assert any("edge1" in message for message in by_id["CLONE-001"])
    manual = [
        row
        for row in drift_report(REPO)["files"]
        if row["path"] == "layers/operacion/manifests/metallb-pools.yaml"
    ]
    assert manual and manual[0]["status"] == "manual"
    assert schema_issues(REPO) == []
    # Solo warnings: el validador sale 0. Los errores sí fallarían.
    assert collect_issues(REPO) == []
    assert validate(REPO) == 0
    ok, problems = check_index(REPO)
    assert ok, problems


def test_api_exposes_the_new_findings_and_the_manual_drift() -> None:
    client = TestClient(create_app(REPO))
    body = client.get("/api/findings").json()
    ids = {item["id"] for item in body["findings"]}
    assert EXPECTED <= ids
    assert body["counts"]["error"] == 0
    drift = client.get("/api/renders/drift").json()
    assert any(
        row["path"] == "layers/operacion/manifests/metallb-pools.yaml" and row["status"] == "manual"
        for row in drift["files"]
    )
    rules = {item["id"] for item in client.get("/api/rules").json()}
    assert {"FAB-001", "FAB-002", "FAB-003", "HARD-001", "HYG-001", "CLONE-001", "EVI-001", "PROC-001"} <= rules
