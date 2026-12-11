"""Modelo de despliegue (`deployments/`) y reglas DEP-001 … DEP-004."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from isot.deployments import (
    ambiguous_precedence,
    load_deployments,
    ordered_components,
    phase_cycles,
    phase_sequence,
    precedence_order,
    unpinned_version,
)
from isot.layers import load_layers
from isot.renders import ContextBuilder
from isot.rules.context import load_context
from isot.rules.evaluate import evaluate

from tests.conftest import seed_mini_repo, write_yaml

# seed_mini_repo: sitio site-a con clúster k8s-prod (template rke2-lab, release «cluster»)
# y hosts server-01 (baremetal) y switch-core (red).


def _model(**extra: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "version": 1,
        "site": "site-a",
        "cluster": "k8s-prod",
        "phases": [
            {"id": "bootstrap"},
            {"id": "day-1", "depends_on": ["bootstrap"]},
        ],
        "inputs": [
            {"id": "versiones", "kind": "file-txt", "path": "deployments/inputs/versions.txt", "precedence": 10},
            {"id": "tag", "kind": "ci-var", "name": "IMAGE_TAG", "precedence": 20},
        ],
        "components": [
            {
                "id": "base",
                "tool": "ansible",
                "phase": "bootstrap",
                "owner": "ansible",
                "hosts": ["server-01"],
                "groups": ["workers"],
            },
            {
                "id": "cluster",
                "tool": "helm",
                "phase": "day-1",
                "owner": "managedchart",
                "release": "cluster",
                "version": "1.0.0",
                "depends_on": ["base"],
                "inputs": ["versiones"],
            },
        ],
    }
    data.update(extra)
    return data


def _seed(root: Path, **extra: Any) -> Path:
    seed_mini_repo(root)
    write_yaml(root / "deployments" / "k8s-prod.yaml", _model(**extra))
    (root / "deployments" / "inputs").mkdir(parents=True, exist_ok=True)
    (root / "deployments" / "inputs" / "versions.txt").write_text("cluster=1.0.0\n", encoding="utf-8")
    return root


def _ids(root: Path, rule_id: str) -> list[str]:
    return [item.message for item in evaluate(root) if item.id == rule_id]


# --- modelo ----------------------------------------------------------------------


def test_sin_carpeta_no_hay_modelo_ni_hallazgos(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    cfg = load_deployments(root)
    assert (cfg.exists, cfg.deployments, cfg.errors) == (False, [], [])
    assert not [item for item in evaluate(root) if item.id.startswith("DEP-")]


def test_carga_fases_componentes_y_entradas(tmp_path: Path) -> None:
    root = _seed(tmp_path)
    cfg = load_deployments(root)
    assert cfg.exists and cfg.errors == []
    deployment = cfg.deployments[0]
    assert (deployment.id, deployment.site, deployment.cluster) == ("k8s-prod", "site-a", "k8s-prod")
    assert phase_sequence(deployment) == ["bootstrap", "day-1"]
    order, cycles = ordered_components(deployment)
    assert [item.id for item in order] == ["base", "cluster"]
    assert cycles == []
    assert [item.id for item in precedence_order(deployment)] == ["versiones", "tag"]
    assert ambiguous_precedence(deployment) == []
    assert cfg.for_scope("site-a", "k8s-prod") is deployment


def test_el_id_sale_del_nombre_del_archivo_y_los_errores_no_lanzan(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    (root / "deployments").mkdir()
    (root / "deployments" / "roto.yaml").write_text("components: [\n", encoding="utf-8")
    write_yaml(root / "deployments" / "otro.yaml", {"components": [{"id": "x", "tool": "nube", "phase": "day-1"}]})
    cfg = load_deployments(root)
    assert [item.id for item in cfg.deployments] == ["otro"]
    assert any("roto.yaml" in message for message in cfg.errors)
    assert any("tool='nube'" in message for message in cfg.errors)


def test_orden_topologico_respeta_depends_on_dentro_de_la_fase(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        components=[
            {"id": "c", "tool": "kubectl", "phase": "day-1", "depends_on": ["b"]},
            {"id": "b", "tool": "kubectl", "phase": "day-1", "depends_on": ["a"]},
            {"id": "a", "tool": "kubectl", "phase": "day-1"},
        ],
    )
    deployment = load_deployments(root).deployments[0]
    order, cycles = ordered_components(deployment)
    assert [item.id for item in order] == ["a", "b", "c"]
    assert cycles == []


def test_fases_sin_declarar_usan_el_orden_canonico(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        phases=None,
        components=[
            {"id": "tarde", "tool": "kubectl", "phase": "cutover"},
            {"id": "temprano", "tool": "kubectl", "phase": "bootstrap"},
            {"id": "medio", "tool": "kubectl", "phase": "day-2"},
        ],
    )
    deployment = load_deployments(root).deployments[0]
    assert phase_sequence(deployment) == ["bootstrap", "day-2", "cutover"]
    order, _cycles = ordered_components(deployment)
    assert [item.id for item in order] == ["temprano", "medio", "tarde"]


def test_version_sin_fijar(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        components=[
            {"id": "sin", "tool": "helm", "phase": "day-1"},
            {"id": "latest", "tool": "gitops", "phase": "day-1", "version": "latest"},
            {"id": "fija", "tool": "helm", "phase": "day-1", "version": "1.2.3"},
            {"id": "manual", "tool": "kubectl", "phase": "day-1"},
        ],
    )
    deployment = load_deployments(root).deployments[0]
    reasons = {item.id: unpinned_version(item) for item in deployment.components}
    assert reasons["sin"] == "sin version"
    assert "latest" in (reasons["latest"] or "")
    assert reasons["fija"] is None
    # kubectl/ansible aplican lo que haya en el repo: la versión no es su dato.
    assert reasons["manual"] is None


def test_el_modelo_entra_como_capa_model_para_xref(tmp_path: Path) -> None:
    root = _seed(tmp_path)
    layer = next(item for item in load_layers(root).layers if item.id == "deployments")
    assert layer.discovered is True
    assert [(source.dialect, source.path) for source in layer.sources] == [
        ("model", "deployments/k8s-prod.yaml")
    ]


def test_el_contexto_de_render_expone_deployment_y_deployments(tmp_path: Path) -> None:
    root = _seed(tmp_path)
    builder = ContextBuilder(load_context(root))
    variables = builder.variables("site-a", "k8s-prod", params={})
    assert variables["deployment"]["id"] == "k8s-prod"
    assert [item["id"] for item in variables["deployment"]["ordered"]] == ["base", "cluster"]
    assert [item["id"] for item in variables["deployments"]] == ["k8s-prod"]
    assert variables["deployment"]["phase_order"] == ["bootstrap", "day-1"]


def test_sin_deployments_el_contexto_trae_none(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    variables = ContextBuilder(load_context(root)).variables("site-a", "k8s-prod", params={})
    assert variables["deployment"] is None
    assert variables["deployments"] == []


# --- reglas ----------------------------------------------------------------------


def test_modelo_limpio_no_emite_hallazgos(tmp_path: Path) -> None:
    root = _seed(tmp_path)
    assert not [item for item in evaluate(root) if item.id.startswith("DEP-")]


def test_dep_001_referencias_rotas(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        components=[
            {"id": "base", "tool": "ansible", "phase": "bootstrap"},
            {"id": "huerfano", "tool": "kubectl", "phase": "day-1", "depends_on": ["no-existe"]},
            {"id": "fase-mala", "tool": "kubectl", "phase": "day-9"},
            {"id": "release-mala", "tool": "helm", "phase": "day-1", "version": "1.0.0", "release": "otro"},
        ],
    )
    messages = _ids(root, "DEP-001")
    assert any("depends_on='no-existe'" in message for message in messages)
    assert any("day-9" in message for message in messages)
    assert any("release='otro'" in message for message in messages)
    assert all(item.severity == "error" for item in evaluate(root) if item.id == "DEP-001")


def test_dep_001_sitio_y_cluster_inexistentes(tmp_path: Path) -> None:
    root = _seed(tmp_path, cluster="no-existe")
    assert any("cluster='no-existe'" in message for message in _ids(root, "DEP-001"))
    root2 = _seed(tmp_path / "otro", site="site-z")
    assert any("site='site-z'" in message for message in _ids(root2, "DEP-001"))


def test_dep_001_avisa_la_dependencia_hacia_una_fase_posterior(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        components=[
            {"id": "pronto", "tool": "kubectl", "phase": "bootstrap", "depends_on": ["tarde"]},
            {"id": "tarde", "tool": "kubectl", "phase": "day-1"},
        ],
    )
    findings = [item for item in evaluate(root) if item.id == "DEP-001"]
    assert any(item.severity == "warning" and "fase posterior" in item.message for item in findings)


def test_dep_002_ciclo_de_componentes_y_de_fases(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        components=[
            {"id": "a", "tool": "kubectl", "phase": "day-1", "depends_on": ["b"]},
            {"id": "b", "tool": "kubectl", "phase": "day-1", "depends_on": ["a"]},
        ],
    )
    deployment = load_deployments(root).deployments[0]
    _order, cycles = ordered_components(deployment)
    assert cycles and set(cycles[0]) == {"a", "b"}
    findings = [item for item in evaluate(root) if item.id == "DEP-002"]
    assert findings and findings[0].severity == "error"
    assert "ciclo de dependencias" in findings[0].message

    root2 = _seed(
        tmp_path / "fases",
        phases=[
            {"id": "bootstrap", "depends_on": ["day-1"]},
            {"id": "day-1", "depends_on": ["bootstrap"]},
        ],
    )
    deployment2 = load_deployments(root2).deployments[0]
    assert phase_cycles(deployment2)
    assert any("ciclo entre fases" in message for message in _ids(root2, "DEP-002"))


def test_dep_003_version_sin_fijar(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        components=[
            {"id": "cluster", "tool": "helm", "phase": "day-1", "release": "cluster", "version": "latest"},
        ],
    )
    findings = [item for item in evaluate(root) if item.id == "DEP-003"]
    assert findings and findings[0].severity == "warning"
    assert "latest" in findings[0].message


def test_dep_004_entrada_inexistente_sin_declarar_y_precedencia_ambigua(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        inputs=[
            {"id": "versiones", "kind": "file-txt", "path": "deployments/inputs/no-esta.txt", "precedence": 10},
            {"id": "alcance", "kind": "file-conf", "path": "deployments/inputs/versions.txt", "precedence": 10},
            {"id": "tag", "kind": "ci-var"},
        ],
        components=[
            {"id": "base", "tool": "ansible", "phase": "bootstrap", "inputs": ["fantasma"]},
        ],
    )
    messages = _ids(root, "DEP-004")
    assert any("no-esta.txt" in message for message in messages)
    assert any("'fantasma' no está declarado" in message for message in messages)
    assert any("precedence=10 repetida" in message for message in messages)
    assert any("no declara el nombre de la variable" in message for message in messages)
    assert all(item.severity == "warning" for item in evaluate(root) if item.id == "DEP-004")


def test_los_hallazgos_se_atribuyen_al_cluster(tmp_path: Path) -> None:
    root = _seed(
        tmp_path,
        components=[{"id": "cluster", "tool": "helm", "phase": "day-1", "version": ""}],
    )
    finding = next(item for item in evaluate(root) if item.id == "DEP-003")
    assert (finding.site, finding.cluster, finding.entity_id) == ("site-a", "k8s-prod", "site-a/k8s-prod")
    assert finding.path == "deployments/k8s-prod.yaml"
    assert finding.remediation


def test_cli_imprime_el_orden_de_aplicacion(tmp_path: Path, capsys) -> None:
    from isot.deployments import main

    root = _seed(tmp_path)
    assert main(["--repo", str(root)]) == 0
    out = capsys.readouterr().out
    assert "bootstrap:" in out and "day-1:" in out
    assert out.index("- base") < out.index("- cluster")
    assert "entrada versiones (file-txt)" in out

    vacio = seed_mini_repo(tmp_path / "vacio")
    assert main(["--repo", str(vacio)]) == 0
    assert "sin deployments/" in capsys.readouterr().out


def test_cli_falla_si_el_modelo_no_se_puede_leer(tmp_path: Path, capsys) -> None:
    from isot.deployments import main

    root = seed_mini_repo(tmp_path)
    (root / "deployments").mkdir()
    (root / "deployments" / "roto.yaml").write_text("components: [\n", encoding="utf-8")
    assert main(["--repo", str(root)]) == 1
    assert "[ERROR]" in capsys.readouterr().out


def test_el_repo_de_ejemplo_declara_un_modelo_sin_hallazgos(repo_root: Path) -> None:
    cfg = load_deployments(repo_root)
    assert [item.id for item in cfg.deployments] == ["site1-apps"]
    assert cfg.errors == []
    assert not [item for item in evaluate(repo_root) if item.id.startswith("DEP-")]
