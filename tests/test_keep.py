"""`helm.sh/resource-policy: keep` (isot/keep.py) y regla K8S-KEEP-001."""

from __future__ import annotations

from pathlib import Path

import yaml

from isot.keep import Folder, disabled_blocks, disabled_keep_blocks, has_keep, is_disabled, orphan_reason, scan_manifests
from isot.layers import LAYERS_FILE
from isot.rules.evaluate import evaluate

from tests.conftest import seed_mini_repo, write_yaml

KEEP = "helm.sh/resource-policy"


def _override(root: Path, values: dict) -> None:
    path = root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["values_overrides"] = [{"release": "cluster", "values_inline": values}]
    write_yaml(path, data)


def _seed_k8s_layer(root: Path, doc: dict, *, name: str = "huerfano.yaml") -> None:
    write_yaml(root / "layers" / "operacion" / "manifests" / name, doc)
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
                    "sources": [{"id": "manifests", "dialect": "k8s", "path": "manifests"}],
                }
            ],
        },
    )


def _keep_findings(root: Path) -> list:
    return [item for item in evaluate(root) if item.id == "K8S-KEEP-001"]


# --- detección -------------------------------------------------------------------


def test_has_keep_reconoce_las_tres_formas() -> None:
    assert has_keep({KEEP: "keep"})
    assert has_keep({"resourcePolicy": "Keep"})
    assert has_keep({"annotations": {KEEP: "keep"}})
    assert has_keep({"metadata": {"annotations": {KEEP: "keep"}}})
    assert not has_keep({KEEP: "delete"})
    assert not has_keep({"enabled": False})
    assert not has_keep("keep")


def test_is_disabled() -> None:
    assert is_disabled({"enabled": False})
    assert is_disabled({"enabled": "off"})
    assert not is_disabled({"enabled": True})
    assert not is_disabled({})


def test_bloques_de_values_apagados_con_keep() -> None:
    values = {
        "storage": {
            "longhorn": {"enabled": False, "resourcePolicy": "keep"},
            "nfs": {"enabled": False},
        },
        "monitoring": {"enabled": True, KEEP: "keep"},
    }
    assert disabled_keep_blocks(values) == ["storage.longhorn"]
    assert disabled_blocks(values) == {
        "longhorn": "storage.longhorn.enabled: false",
        "nfs": "storage.nfs.enabled: false",
    }


def test_disabled_blocks_lee_el_interruptor_como_valor() -> None:
    assert disabled_blocks({"addons": {"longhorn": "disabled"}}) == {
        "longhorn": "addons.longhorn: disabled"
    }


def test_scan_manifests_y_orphan_reason(tmp_path: Path) -> None:
    root = tmp_path
    write_yaml(
        root / "manifests" / "app.yaml",
        {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {
                "name": "longhorn-driver",
                "namespace": "longhorn-system",
                "annotations": {KEEP: "keep"},
                "labels": {"app.kubernetes.io/instance": "longhorn"},
            },
            "spec": {"suspend": True},
        },
    )
    write_yaml(root / "manifests" / "otro.yaml", {"kind": "ConfigMap", "metadata": {"name": "sin-keep"}})
    docs = scan_manifests(root, [Folder(path="manifests", site="site-a", cluster="k8s-prod", layer="operacion")])
    assert [doc.name for doc in docs] == ["longhorn-driver"]
    doc = docs[0]
    assert (doc.release, doc.self_disabled, doc.layer) == ("longhorn", "spec.suspend: true", "operacion")
    assert orphan_reason(doc, {}) == "spec.suspend: true"
    sin_suspender = doc.__class__(**{**doc.to_dict(), "self_disabled": None})
    assert orphan_reason(sin_suspender, {"longhorn": "storage.longhorn.enabled: false"}) == (
        "los values declaran storage.longhorn.enabled: false"
    )
    assert orphan_reason(sin_suspender, {}) is None


# --- regla -----------------------------------------------------------------------


def test_repo_sin_keep_no_emite(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    assert _keep_findings(root) == []


def test_values_apagado_con_keep(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    _override(root, {"storage": {"longhorn": {"enabled": False, "resourcePolicy": "keep"}}})
    findings = _keep_findings(root)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.severity == "warning"
    assert (finding.site, finding.cluster) == ("site-a", "k8s-prod")
    assert "storage.longhorn" in finding.message and "huérfano" in finding.message
    assert finding.remediation


def test_manifiesto_de_capa_apagado_en_si_mismo(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    _seed_k8s_layer(
        root,
        {
            "apiVersion": "helm.cattle.io/v1",
            "kind": "HelmChart",
            "metadata": {"name": "logging", "annotations": {KEEP: "keep"}},
            "spec": {"suspend": True},
        },
    )
    findings = _keep_findings(root)
    assert len(findings) == 1
    assert findings[0].path == "layers/operacion/manifests/huerfano.yaml"
    assert "capa operacion" in findings[0].message
    assert "spec.suspend: true" in findings[0].message


def test_manifiesto_de_capa_que_los_values_apagan(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    _override(root, {"storage": {"longhorn": {"enabled": False}}})
    _seed_k8s_layer(
        root,
        {
            "apiVersion": "apps/v1",
            "kind": "DaemonSet",
            "metadata": {
                "name": "longhorn-manager",
                "namespace": "longhorn-system",
                "annotations": {KEEP: "keep"},
                "labels": {"app.kubernetes.io/instance": "longhorn"},
            },
        },
    )
    findings = _keep_findings(root)
    assert len(findings) == 1
    assert "longhorn-system/DaemonSet/longhorn-manager" in findings[0].message
    assert "storage.longhorn.enabled: false" in findings[0].message


def test_manifiesto_de_capa_que_sigue_activo_no_emite(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    _seed_k8s_layer(
        root,
        {
            "apiVersion": "apps/v1",
            "kind": "DaemonSet",
            "metadata": {"name": "longhorn-manager", "annotations": {KEEP: "keep"}},
        },
    )
    assert _keep_findings(root) == []


def test_salida_de_renders_tambien_se_revisa(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(
        root / "rendered" / "site-a" / "k8s-prod" / "viejo.yaml",
        {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": {"name": "legacy-lb", "annotations": {KEEP: "keep"}},
            "spec": {"enabled": False},
        },
    )
    findings = _keep_findings(root)
    assert len(findings) == 1
    assert "salida de renders" in findings[0].message
    assert findings[0].path == "rendered/site-a/k8s-prod/viejo.yaml"
