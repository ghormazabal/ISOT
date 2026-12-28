"""Ficha de sitio y extras de clúster para el panel Detalle."""

from __future__ import annotations

from fastapi.testclient import TestClient

from isot.ficha import cluster_ops, site_ficha
from isot.paths import tool_root
from isot.web import create_app

SHOWCASE = tool_root() / "examples" / "showcase-repo"


def test_site_ficha_showcase_core1_correlates_ops() -> None:
    ficha = site_ficha(SHOWCASE, "core1")
    assert ficha["site"] == "core1"
    assert ficha["services"]["ntp"] == ["10.16.1.11"]
    assert ficha["services"]["dns"] == ["10.16.1.13"]
    assert ficha["hardening"]["mode"] == "remediate"
    assert ficha["fabric"]["asn"]["spine"] == 65001
    names = {item["name"] for item in ficha["clusters"]}
    assert names == {"core1-platform", "core1-apps", "core1-storage"}
    vips = {(item["cluster"], item["name"], item["ip"]) for item in ficha["vips"]}
    assert ("core1-platform", "api", "10.16.4.5") in vips
    assert ("core1-platform", "ingress", "10.16.4.31") in vips
    assert ("core1-apps", "api", "10.16.4.35") in vips
    assert ("core1-apps", "ingress", "10.16.4.51") in vips
    api_vips = [row for row in ficha["vips"] if row["name"] == "api"]
    assert api_vips
    assert all(row["vlan"] == 400 and row["subnet"] == "SERVICES" for row in api_vips)
    assert "100" in ficha["hosts_by_vlan"]
    assert any(item["hostname"] == "core1-cp-01" for item in ficha["hosts_by_vlan"]["100"])
    assert {item["id"] for item in ficha["deployments"]} == {"core1-platform", "core1-apps"}
    assert any(item["id"] == "core1-platform-day1" for item in ficha["procedures"])
    assert any(item["id"] == "core1-audit-2026-12-01" for item in ficha["evidence"])


def test_cluster_ops_includes_deployment_and_observed() -> None:
    platform = cluster_ops(SHOWCASE, "core1", "core1-platform")
    assert platform["status"] == "active"
    assert platform["deployment"]["id"] == "core1-platform"
    assert platform["deployment"]["phase_order"] == ["bootstrap", "day-1", "day-2", "cutover"]
    assert platform["registries"]["mirrors"]
    assert any(item["id"] == "rke2-server-ca" for item in platform["artifacts"])
    assert any(item["path"] == "deployments/core1-platform.yaml" for item in platform["config_files"])
    apps = cluster_ops(SHOWCASE, "core1", "core1-apps")
    assert apps["observed"]
    assert apps["observed"][0]["differences"][0]["path"] == "customValues.replicas"


def test_api_site_ficha_and_cluster_ops() -> None:
    client = TestClient(create_app(SHOWCASE))
    ficha = client.get("/api/sites/core1/ficha")
    assert ficha.status_code == 200
    body = ficha.json()
    assert body["hardening"]["mode"] == "remediate"
    cluster = client.get("/api/sites/core1/clusters/core1-platform")
    assert cluster.status_code == 200
    payload = cluster.json()
    assert payload["deployment"]["id"] == "core1-platform"
    assert payload["data"]["metallb"]["vips"]["api"] == "10.16.4.5"
    missing = client.get("/api/sites/no-such/ficha")
    assert missing.status_code == 404


def test_demo_site_ficha_without_optional_blocks(repo_root) -> None:
    ficha = site_ficha(repo_root, "site1")
    assert ficha["site"] == "site1"
    assert ficha["fabric"] is None
    assert ficha["hardening"] is None
    manager = cluster_ops(repo_root, "site1", "site1-manager")
    names = {item["name"] for item in manager["vips"]}
    assert "rancher_api_ingress" in names
