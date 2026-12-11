"""Estrategia merge/replace de values y regla K8S-VAL-001."""

from __future__ import annotations

from pathlib import Path

import yaml

from isot.helm import (
    cluster_values_diff,
    charts_from_doc,
    diff_maps,
    dropped_keys,
    merge_values,
    override_entry,
    parse_replace_keys,
    parse_strategy,
    resolve_strategy,
)
from isot.rules.evaluate import evaluate
from isot.validator import collect_issues

from tests.conftest import seed_mini_repo, write_yaml

DEFAULTS = {
    "customValues": {"ingress": {"enabled": True}, "hosts": ["apps.example.net"], "replicas": 2},
    "image": {"tag": "1.4.2"},
}


def test_parse_strategy_and_replace_keys() -> None:
    assert parse_strategy("replace") == "replace"
    assert parse_strategy("MERGE") == "merge"
    assert parse_strategy("deep") == ""
    assert parse_strategy(None) == ""
    assert parse_replace_keys("customValues") == ["customValues"]
    assert parse_replace_keys([".customValues.", "ingress.hosts", "customValues"]) == [
        "customValues",
        "ingress.hosts",
    ]
    assert parse_replace_keys({"a": 1}) == []


def test_merge_is_the_default_and_stays_deep() -> None:
    effective = merge_values(DEFAULTS, {"customValues": {"replicas": 5}})
    assert effective["customValues"]["replicas"] == 5
    assert effective["customValues"]["ingress"] == {"enabled": True}
    assert effective["image"]["tag"] == "1.4.2"


def test_replace_strategy_drops_the_whole_tree() -> None:
    effective = merge_values(DEFAULTS, {"customValues": {"replicas": 5}}, strategy="replace")
    assert effective == {"customValues": {"replicas": 5}}
    assert dropped_keys(DEFAULTS, {"customValues": {"replicas": 5}}, strategy="replace") == ["image"]


def test_replace_keys_only_affect_that_block() -> None:
    override = {"customValues": {"replicas": 5}}
    effective = merge_values(DEFAULTS, override, replace_keys=["customValues"])
    assert effective["customValues"] == {"replicas": 5}
    assert effective["image"]["tag"] == "1.4.2"
    assert dropped_keys(DEFAULTS, override, replace_keys=["customValues"]) == [
        "customValues.ingress",
        "customValues.hosts",
    ]


def test_replace_keys_without_the_block_in_the_override_lose_nothing() -> None:
    override = {"image": {"tag": "1.5.0"}}
    assert dropped_keys(DEFAULTS, override, replace_keys=["customValues"]) == []
    assert merge_values(DEFAULTS, override, replace_keys=["customValues"])["customValues"] == DEFAULTS["customValues"]


def test_diff_maps_marks_lost_keys_as_dropped() -> None:
    rows = {row["path"]: row for row in diff_maps(DEFAULTS, {"customValues": {"replicas": 5}}, strategy="replace")}
    assert rows["image.tag"]["status"] == "dropped"
    assert rows["image.tag"]["effective"] is None
    assert rows["customValues.replicas"]["status"] == "overridden"
    assert rows["customValues.ingress.enabled"]["status"] == "dropped"
    # Sin estrategia declarada nada se pierde (retrocompatible).
    merged = {row["path"]: row for row in diff_maps(DEFAULTS, {"customValues": {"replicas": 5}})}
    assert not any(row["status"] == "dropped" for row in merged.values())


def test_resolve_strategy_prefers_the_override() -> None:
    chart = charts_from_doc({"charts": [{"name": "apps", "values_strategy": "replace"}]})[0]
    assert resolve_strategy(chart, None) == ("replace", [])
    assert resolve_strategy(chart, {"release": "apps", "values_strategy": "merge"}) == ("merge", [])
    assert resolve_strategy(chart, {"release": "apps", "replace_keys": ["customValues"]}) == (
        "replace",
        ["customValues"],
    )


def _seed_replace_repo(
    tmp_path: Path,
    chart_extra: dict[str, object] | None = None,
    **override_extra: object,
) -> Path:
    root = seed_mini_repo(tmp_path)
    write_yaml(
        root / "cluster-templates" / "rke2-lab" / "template.yaml",
        {
            "template_name": "rke2-lab",
            "distro": "rke2",
            "charts": [
                {
                    "name": "cluster",
                    "chart": "rke2-lab",
                    "version": "1.0.0",
                    "values_ref": "values/cluster.yaml",
                    **(chart_extra if chart_extra is not None else {"replace_keys": ["customValues"]}),
                }
            ],
        },
    )
    write_yaml(root / "cluster-templates" / "rke2-lab" / "values" / "cluster.yaml", DEFAULTS)
    cluster = yaml.safe_load((root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml").read_text(encoding="utf-8"))
    cluster["values_overrides"] = [
        {"release": "cluster", "values_inline": {"customValues": {"replicas": 5}}, **override_extra}
    ]
    write_yaml(root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml", cluster)
    return root


def test_cluster_values_diff_exposes_the_strategy(tmp_path: Path) -> None:
    root = _seed_replace_repo(tmp_path)
    template_path = root / "cluster-templates" / "rke2-lab" / "template.yaml"
    cluster = yaml.safe_load((root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml").read_text(encoding="utf-8"))
    cluster["_site"] = "site-a"
    diff = cluster_values_diff(root, cluster, template_path, yaml.safe_load(template_path.read_text(encoding="utf-8")))
    release = next(item for item in diff["releases"] if item["release"] == "cluster")
    assert release["values_strategy"] == "merge"
    assert release["replace_keys"] == ["customValues"]
    assert release["dropped"] == 2


def test_k8s_val_001_lists_the_sibling_keys_that_are_lost(tmp_path: Path) -> None:
    root = _seed_replace_repo(tmp_path)
    findings = [item for item in evaluate(root) if item.id == "K8S-VAL-001"]
    assert len(findings) == 1
    finding = findings[0]
    assert finding.severity == "warning"
    assert finding.site == "site-a"
    assert finding.cluster == "k8s-prod"
    assert "customValues.ingress" in finding.message
    assert "customValues.hosts" in finding.message
    assert finding.remediation["target"] == "values"


def test_k8s_val_001_silent_when_the_override_repeats_the_siblings(tmp_path: Path) -> None:
    root = _seed_replace_repo(tmp_path)
    cluster_path = root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml"
    cluster = yaml.safe_load(cluster_path.read_text(encoding="utf-8"))
    cluster["values_overrides"][0]["values_inline"]["customValues"] = {
        "replicas": 5,
        "ingress": {"enabled": False},
        "hosts": ["apps.example.net"],
    }
    write_yaml(cluster_path, cluster)
    assert [item for item in evaluate(root) if item.id == "K8S-VAL-001"] == []


def test_override_strategy_merge_cancels_the_chart_replace(tmp_path: Path) -> None:
    replace_chart = {"values_strategy": "replace"}
    assert [item for item in evaluate(_seed_replace_repo(tmp_path / "replace", replace_chart)) if item.id == "K8S-VAL-001"]
    root = _seed_replace_repo(tmp_path / "merge", replace_chart, values_strategy="merge")
    assert [item for item in evaluate(root) if item.id == "K8S-VAL-001"] == []


def test_invalid_strategy_is_an_integrity_issue(tmp_path: Path) -> None:
    root = _seed_replace_repo(tmp_path, values_strategy="deep-merge")
    issues = collect_issues(root)
    assert any("values_strategy='deep-merge'" in issue for issue in issues)


def test_demo_repo_has_no_values_strategy_findings(repo_root: Path) -> None:
    """Los repos existentes no cambian: sin estrategia declarada, nada se pierde."""
    assert [item for item in evaluate(repo_root) if item.id == "K8S-VAL-001"] == []


def test_override_entry_returns_the_raw_item() -> None:
    cluster = {"values_overrides": [{"release": "apps", "values_strategy": "replace"}]}
    assert override_entry(cluster, "apps")["values_strategy"] == "replace"
    assert override_entry(cluster, "otro") is None
