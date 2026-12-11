"""Fabric opcional, render genérico y reglas FAB-001…FAB-003."""

from __future__ import annotations

from pathlib import Path

import json

from isot.fabric import asn_is_private, check_fabric, load_fabrics
from isot.renders import find_template, render_template
from isot.rules.context import load_context
from isot.rules.evaluate import evaluate
from isot.renders import ContextBuilder

from tests.conftest import seed_mini_repo, write_yaml


def _ids(root: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for item in evaluate(root):
        out.setdefault(item.id, []).append(item.message)
    return out


def test_private_asn_ranges() -> None:
    assert asn_is_private(65001)
    assert asn_is_private(64512)
    assert asn_is_private(65534)
    assert asn_is_private(4200000000)
    assert not asn_is_private(64496)
    assert not asn_is_private(65535)
    assert not asn_is_private(1)


def test_fabric_rules_and_silence_without_the_folder(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    assert "FAB-001" not in _ids(root)
    write_yaml(
        root / "sites" / "site-a" / "fabric" / "index.yaml",
        {
            "version": 1,
            "roles": {"spine": 64496, "leaf": {"asn": 65002, "private": True}},
            "vxlan": [
                {"vlan": 100, "vni": 10100, "name": "mgmt"},
                {"vlan": 300, "vni": 10100, "name": "otra"},
            ],
            "peers": [{"name": "upstream-a", "remote_asn": 1, "peer_ip": "192.0.2.1", "private": True}],
            "syslog": ["10.0.1.20"],
            "ntp": ["10.0.1.21"],
        },
    )
    ids = _ids(root)
    assert any("duplicado" in message for message in ids["FAB-001"])
    assert any("VLAN 300" in message for message in ids["FAB-002"])
    assert any("64496" in message for message in ids["FAB-003"])
    assert any("upstream-a" in message for message in ids["FAB-003"])
    # site-b no declara fabric: no se le inventan hallazgos.
    assert all("site-b" not in message for message in ids["FAB-001"] + ids["FAB-002"] + ids["FAB-003"])


def test_invalid_fabric_yaml_is_an_error(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    path = root / "sites" / "site-a" / "fabric" / "index.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("roles: [no-es-un-mapa]\n", encoding="utf-8")
    messages = _ids(root)["FAB-001"]
    assert any("roles" in message for message in messages)
    fabrics = load_fabrics(root, __import__("isot.inventory", fromlist=["load_catalog"]).load_catalog(root)[0])
    assert fabrics.issues and fabrics.fabrics == []


def test_check_skips_vlans_when_the_topology_declares_none() -> None:
    from isot.fabric import Fabric, VniMap

    fabric = Fabric(site="lab", path="sites/lab/fabric/index.yaml", vxlan=[VniMap(100, 10100, "a", "x")])
    assert check_fabric(fabric, None) == []


def test_fabric_switch_render_is_generic_json(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    write_yaml(
        root / "sites" / "site-a" / "fabric" / "index.yaml",
        {
            "roles": {"spine": 65001, "leaf": 65002},
            "vxlan": [{"vlan": 100, "vni": 10100, "name": "mgmt"}],
            "peers": [{"name": "upstream-a", "remote_asn": 64512, "peer_ip": "192.0.2.1"}],
            "syslog": ["10.0.1.20"],
            "ntp": ["10.0.1.21"],
        },
    )
    template = find_template(root, "fabric-switch")
    assert template is not None and template.source == "bundled"
    result = render_template(template, ContextBuilder(load_context(root)), site="site-a", instance_id="fabric")
    assert result.ok, result.errors
    body = result.files[0]["content"]
    data = json.loads(body)
    assert data["asn"] == {"spine": 65001, "leaf": 65002}
    assert data["vxlan"][0]["vni"] == 10100
    assert "cisco" not in body.lower() and "juniper" not in body.lower()
    bare = render_template(template, ContextBuilder(load_context(root)), site="site-b", instance_id="fabric")
    assert bare.ok and json.loads(bare.files[0]["content"])["fabric"] is None
