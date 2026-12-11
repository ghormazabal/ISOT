"""Vars de hardening y HARD-001."""

from __future__ import annotations

from pathlib import Path

from isot.rules.evaluate import evaluate

from tests.conftest import seed_mini_repo, write_yaml


def _messages(root: Path) -> list[str]:
    return [item.message for item in evaluate(root) if item.id == "HARD-001"]


def test_hardening_matches_topology_services(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    topo = root / "sites" / "site-a" / "topology" / "index.yaml"
    data = __import__("yaml").safe_load(topo.read_text(encoding="utf-8"))
    data["services"] = {"syslog": ["10.0.1.20"], "ntp": ["10.0.1.21"]}
    write_yaml(topo, data)
    write_yaml(
        root / "sites" / "site-a" / "hardening" / "vars.yaml",
        {"version": 1, "mode": "audit", "users": [{"name": "ops", "groups": ["wheel"]}], "syslog": ["10.0.1.20"], "ntp": ["10.0.1.21:123"]},
    )
    assert _messages(root) == []


def test_hardening_syslog_out_of_sync_and_bad_mode(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    topo = root / "sites" / "site-a" / "topology" / "index.yaml"
    data = __import__("yaml").safe_load(topo.read_text(encoding="utf-8"))
    data["services"] = {"syslog": ["10.0.1.20"], "ntp": ["10.0.1.21"]}
    write_yaml(topo, data)
    write_yaml(
        root / "sites" / "site-a" / "hardening" / "vars.yaml",
        {"mode": "audit", "syslog": ["10.0.1.99"], "ntp": ["10.0.1.21"]},
    )
    messages = _messages(root)
    assert any("syslog" in message and "10.0.1.99" in message for message in messages)
    assert not any(item.severity == "error" for item in evaluate(root) if item.id == "HARD-001")
    write_yaml(root / "sites" / "site-a" / "hardening" / "vars.yaml", {"mode": "aplicar", "syslog": ["10.0.1.20"]})
    assert any(item.severity == "error" for item in evaluate(root) if item.id == "HARD-001")


def test_ansible_vars_layer_is_also_checked(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    topo = root / "sites" / "site-a" / "topology" / "index.yaml"
    data = __import__("yaml").safe_load(topo.read_text(encoding="utf-8"))
    data["services"] = {"ntp": ["10.0.1.21"]}
    write_yaml(topo, data)
    write_yaml(
        root / "layers.yaml",
        {
            "version": 1,
            "layers": [
                {
                    "id": "hardening",
                    "path": "layers/hardening",
                    "site": "site-a",
                    "sources": [{"id": "vars", "dialect": "ansible-vars", "path": "vars.yml"}],
                }
            ],
        },
    )
    write_yaml(root / "layers" / "hardening" / "vars.yml", {"ntp": ["10.0.1.88"]})
    assert any("ntp" in message and "10.0.1.88" in message for message in _messages(root))


def test_no_canonical_service_means_no_finding(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path / "inv")
    write_yaml(root / "sites" / "site-a" / "hardening" / "vars.yaml", {"syslog": ["10.9.9.9"], "ntp": ["10.9.9.8"]})
    assert _messages(root) == []
