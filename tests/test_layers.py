"""Capas externas (`layers.yaml`), parsers por dialecto y regla XREF-001."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from isot import layers
from isot.layers import (
    LAYERS_FILE,
    canonical_from_root,
    classify,
    compare_repos,
    cross_check,
    extract_all,
    load_layers,
    shared_values,
    xref_report,
)
from isot.rules.evaluate import evaluate

from tests.conftest import seed_mini_repo, write_yaml

# site-a (seed_mini_repo): mgmt 10.0.1.0/24 (VLAN 100), DCI 192.0.2.0/24 (VLAN 4094),
# devices switch-core y server-01, clúster k8s-prod.


def _seed_layers(root: Path, *, syslog: str = "10.0.1.20") -> Path:
    topology = root / "sites" / "site-a" / "topology" / "index.yaml"
    data = yaml.safe_load(topology.read_text(encoding="utf-8"))
    data["services"] = {"syslog": ["10.0.1.20"], "ntp": ["10.0.1.21"], "dns": ["10.0.1.22"]}
    write_yaml(topology, data)
    write_yaml(
        root / "layers" / "operacion" / "manifests" / "metallb.yaml",
        {
            "apiVersion": "metallb.io/v1beta1",
            "kind": "IPAddressPool",
            "metadata": {"name": "mgmt"},
            "spec": {"addresses": ["10.0.1.50/32"], "vlan": 100},
        },
    )
    write_yaml(
        root / "layers" / "operacion" / "values-k8s-prod.yaml",
        {"logging": {"syslogHost": syslog}, "nodeSelector": {"hostname": "server-01"}},
    )
    (root / "layers" / "hardening").mkdir(parents=True, exist_ok=True)
    (root / "layers" / "hardening" / "limits.conf").write_text(
        f"NTP_SERVER=10.0.1.21\nSYSLOG_HOST={syslog}\n# comentario\n",
        encoding="utf-8",
    )
    write_yaml(
        root / LAYERS_FILE,
        {
            "version": 1,
            "layers": [
                {
                    "id": "operacion",
                    "path": "layers/operacion",
                    "site": "site-a",
                    "cluster": "k8s-prod",
                    "sources": [
                        {"id": "manifests", "dialect": "k8s", "path": "manifests"},
                        {"id": "overlay", "dialect": "helm-values", "path": "values-k8s-prod.yaml"},
                    ],
                },
                {
                    "id": "hardening",
                    "path": "layers/hardening",
                    "site": "site-a",
                    "sources": [{"id": "limites", "dialect": "env", "path": "limits.conf"}],
                },
            ],
        },
    )
    return root


# --- parsers ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("syslogHost", "10.0.1.20", [("syslog", "10.0.1.20")]),
        ("SYSLOG_HOST", "udp://10.0.1.20:514", [("syslog", "10.0.1.20")]),
        ("ntp_servers", "pool.example.net", [("ntp", "pool.example.net")]),
        ("nameservers", "10.0.1.22", [("dns", "10.0.1.22")]),
        ("vlan", 100, [("vlan", "100")]),
        ("vlan", "4095", []),
        ("addresses", "10.0.1.50/32", [("cidr", "10.0.1.50/32")]),
        ("gateway", "10.0.1.1", [("ip", "10.0.1.1")]),
        ("hostname", "server-01", [("hostname", "server-01")]),
        ("replicas", 3, []),
        ("enabled", True, []),
        ("password", "10.0.1.1", []),
        ("ip", "${MGMT_IP}", []),
    ],
)
def test_classify_pairs(key: str, value: object, expected: list[tuple[str, str]]) -> None:
    assert classify(key, value) == expected


def test_env_parser_reads_key_value_lines() -> None:
    rows = layers._env_pairs("export SYSLOG_HOST=10.0.1.20\n# nada\nDNS=10.0.1.22, 10.0.1.23\n[grupo]\n")
    assert ("línea 1", "SYSLOG_HOST", "10.0.1.20") in rows
    assert ("línea 3", "DNS", "10.0.1.23") in rows


def test_yaml_parser_handles_multi_document_and_ansible_hosts() -> None:
    rows = layers._yaml_pairs("vlan: 100\n---\nall:\n  hosts:\n    server-01: {}\n")
    assert ("[0].vlan", "vlan", 100) in rows
    assert ("[1].all.hosts.server-01", "hostname", "server-01") in rows


def test_invalid_yaml_in_a_source_is_skipped(tmp_path: Path) -> None:
    assert layers._yaml_pairs("a: [\n") == []


# --- carga de layers.yaml --------------------------------------------------------


def test_load_layers_without_the_file(tmp_path: Path) -> None:
    cfg = load_layers(seed_mini_repo(tmp_path))
    assert cfg.exists is False
    assert cfg.layers == [] and cfg.observed == [] and cfg.errors == []


def test_load_layers_reads_layers_and_sources(tmp_path: Path) -> None:
    cfg = load_layers(_seed_layers(seed_mini_repo(tmp_path)))
    assert [layer.id for layer in cfg.layers] == ["operacion", "hardening"]
    overlay = next(item for item in cfg.sources if item.id == "overlay")
    assert overlay.path == "layers/operacion/values-k8s-prod.yaml"
    assert overlay.site == "site-a" and overlay.cluster == "k8s-prod"
    assert cfg.errors == []


def test_load_layers_reports_bad_declarations(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(
        root / LAYERS_FILE,
        {
            "version": 1,
            "layers": [
                {"id": "Mala", "path": "x"},
                {"id": "fuga", "path": "../fuera"},
                {"id": "ok", "path": "layers/ok", "sources": [{"id": "s", "dialect": "terraform", "path": "a.tf"}]},
            ],
        },
    )
    cfg = load_layers(root)
    assert any("id='Mala'" in message for message in cfg.errors)
    assert any("ruta inválida" in message for message in cfg.errors)
    assert any("dialect='terraform'" in message for message in cfg.errors)
    assert [layer.id for layer in cfg.layers] == ["ok"]


def test_load_layers_survives_broken_yaml(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    (root / LAYERS_FILE).write_text("layers: [\n", encoding="utf-8")
    cfg = load_layers(root)
    assert cfg.exists is True and cfg.layers == []
    assert any("no se pudo leer" in message for message in cfg.errors)


# --- cruce con el inventario -----------------------------------------------------


def test_cross_check_is_quiet_when_the_layers_match(tmp_path: Path) -> None:
    root = _seed_layers(seed_mini_repo(tmp_path))
    mismatches = cross_check(extract_all(root), canonical_from_root(root))
    assert mismatches == []


def test_cross_check_flags_ip_vlan_hostname_and_endpoints(tmp_path: Path) -> None:
    root = _seed_layers(seed_mini_repo(tmp_path))
    write_yaml(
        root / "layers" / "operacion" / "manifests" / "metallb.yaml",
        {
            "kind": "IPAddressPool",
            "spec": {"gateway": "198.51.100.5", "vlan": 999, "addresses": ["198.51.100.0/24"]},
        },
    )
    write_yaml(
        root / "layers" / "operacion" / "values-k8s-prod.yaml",
        {"logging": {"syslogHost": "10.0.1.99"}, "nodeSelector": {"hostname": "server-99"}},
    )
    messages = [item.message for item in cross_check(extract_all(root), canonical_from_root(root))]
    assert any("IP 198.51.100.5 no cae en ninguna subred" in message for message in messages)
    assert any("CIDR 198.51.100.0/24" in message for message in messages)
    assert any("VLAN 999 no está en la topología" in message for message in messages)
    assert any("hostname server-99 no existe" in message for message in messages)
    assert any("endpoint syslog 10.0.1.99 distinto del canónico" in message for message in messages)


def test_cross_check_flags_the_same_endpoint_with_two_values(tmp_path: Path) -> None:
    root = _seed_layers(seed_mini_repo(tmp_path), syslog="10.0.1.20")
    (root / "layers" / "hardening" / "limits.conf").write_text("SYSLOG_HOST=10.0.1.30\n", encoding="utf-8")
    mismatches = cross_check(extract_all(root), canonical_from_root(root))
    conflicts = [item for item in mismatches if item.kind == "conflict"]
    assert conflicts, [item.message for item in mismatches]
    assert any("difiere del de otras capas" in item.message for item in conflicts)


def test_cross_check_without_canonical_services_says_nothing(tmp_path: Path) -> None:
    """Si la topología no declara services, no se inventa un canónico."""
    root = seed_mini_repo(tmp_path)
    _seed_layers(root)
    topology = root / "sites" / "site-a" / "topology" / "index.yaml"
    data = yaml.safe_load(topology.read_text(encoding="utf-8"))
    data.pop("services")
    write_yaml(topology, data)
    (root / "layers" / "hardening" / "limits.conf").write_text("SYSLOG_HOST=10.0.1.99\n", encoding="utf-8")
    mismatches = cross_check(extract_all(root), canonical_from_root(root))
    assert not any("distinto del canónico" in item.message for item in mismatches)
    # El desacuerdo entre capas sí se marca: no necesita un canónico.
    assert any(item.kind == "conflict" for item in mismatches)


# --- regla XREF-001 ---------------------------------------------------------------


def test_xref_rule_only_fires_with_layers(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    assert [item for item in evaluate(root) if item.id == "XREF-001"] == []


def test_xref_rule_reports_the_mismatch(tmp_path: Path) -> None:
    root = _seed_layers(seed_mini_repo(tmp_path), syslog="10.0.1.99")
    findings = [item for item in evaluate(root) if item.id == "XREF-001"]
    assert findings
    assert all(item.severity == "warning" for item in findings)
    assert any(item.site == "site-a" for item in findings)
    assert any("endpoint syslog 10.0.1.99" in item.message for item in findings)


def test_xref_rule_reports_layers_yaml_errors(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(root / LAYERS_FILE, {"version": 2, "layers": []})
    findings = [item for item in evaluate(root) if item.id == "XREF-001"]
    assert any("version=2" in item.message for item in findings)


def test_demo_repo_has_no_xref_findings(repo_root: Path) -> None:
    assert [item for item in evaluate(repo_root) if item.id == "XREF-001"] == []


# --- informe y comparación entre repositorios ------------------------------------


def test_xref_report_payload(tmp_path: Path) -> None:
    root = _seed_layers(seed_mini_repo(tmp_path), syslog="10.0.1.99")
    report = xref_report(root)
    assert report["observations"] > 0
    assert report["counts"]["syslog"] >= 1
    assert [layer["id"] for layer in report["layers"]] == ["operacion", "hardening"]


def test_shared_values_mixes_canonical_and_layers(tmp_path: Path) -> None:
    values = shared_values(_seed_layers(seed_mini_repo(tmp_path)))
    assert "10.0.1.0/24" in values["site-a"]["cidr"]
    assert "100" in values["site-a"]["vlan"]
    assert values["site-a"]["syslog"] == ["10.0.1.20"]


def test_compare_repos_is_read_only_and_lists_differences(tmp_path: Path) -> None:
    left = _seed_layers(seed_mini_repo(tmp_path / "a"), syslog="10.0.1.20")
    right = _seed_layers(seed_mini_repo(tmp_path / "b"), syslog="10.0.1.99")
    before = {path.name: path.read_bytes() for path in right.rglob("*") if path.is_file()}
    report = compare_repos(left, right, label_a="a", label_b="b")
    assert any(row["kind"] == "syslog" and row["status"] == "different" for row in report["differences"])
    assert {path.name: path.read_bytes() for path in right.rglob("*") if path.is_file()} == before


def test_compare_identical_repos_has_no_differences(tmp_path: Path) -> None:
    left = _seed_layers(seed_mini_repo(tmp_path / "a"))
    right = _seed_layers(seed_mini_repo(tmp_path / "b"))
    assert compare_repos(left, right)["differences"] == []


# --- CLI ---------------------------------------------------------------------------


def test_cli_xref_exits_1_with_mismatches(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _seed_layers(seed_mini_repo(tmp_path), syslog="10.0.1.99")
    assert layers.main(["--repo", str(root)]) == 1
    assert "endpoint syslog 10.0.1.99" in capsys.readouterr().out


def test_cli_xref_exits_0_when_aligned(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _seed_layers(seed_mini_repo(tmp_path))
    assert layers.main(["--repo", str(root), "--format", "json"]) == 0
    assert '"mismatches": []' in capsys.readouterr().out


def test_cli_xref_against_another_repo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    left = _seed_layers(seed_mini_repo(tmp_path / "a"), syslog="10.0.1.20")
    right = _seed_layers(seed_mini_repo(tmp_path / "b"), syslog="10.0.1.99")
    assert layers.main(["--repo", str(left), "--against", str(right)]) == 1
    out = capsys.readouterr().out
    assert "sin escribir en ninguno" in out
    assert "syslog" in out


def test_cli_xref_rejects_an_unknown_against(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _seed_layers(seed_mini_repo(tmp_path))
    assert layers.main(["--repo", str(root), "--against", str(tmp_path / "nope")]) == 2
    assert "no es un id de isot.yaml" in capsys.readouterr().err
