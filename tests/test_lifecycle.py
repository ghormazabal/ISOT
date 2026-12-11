"""Ciclo de vida (`status`), higiene del repo de datos y regla LIFE-001."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import yaml

from isot.layers import LAYERS_FILE, load_layers
from isot.lifecycle import DRAFT_MAX_DAYS, age_in_days, collect_entities, parse_status, scan
from isot.rules.context import load_context
from isot.rules.evaluate import evaluate

from tests.conftest import git_init_and_commit, seed_mini_repo, write_yaml

LATER = date.today() + timedelta(days=DRAFT_MAX_DAYS + 30)


def _set_cluster_status(root: Path, status: str) -> None:
    path = root / "sites" / "site-a" / "clusters" / "k8s-prod.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["status"] = status
    write_yaml(path, data)


def _kinds(issues: list) -> set[str]:
    return {issue.kind for issue in issues}


def test_parse_status_normaliza_y_descarta_lo_desconocido() -> None:
    assert parse_status(" Draft ") == "draft"
    assert parse_status("canary") == "canary"
    assert parse_status("en-revision") is None
    assert parse_status(None) is None


def test_repo_limpio_sin_status_no_tiene_hallazgos(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    assert scan(root) == []
    assert not [item for item in evaluate(root) if item.id == "LIFE-001"]


def test_las_entidades_llevan_su_status_y_quien_las_usa(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    _set_cluster_status(root, "canary")
    entities = collect_entities(root, load_context(root))
    cluster = next(item for item in entities if item.kind == "cluster" and item.label == "site-a/k8s-prod")
    assert cluster.status == "canary"
    template = next(item for item in entities if item.kind == "template" and item.label == "rke2-lab")
    assert template.used_by == ("site-a/k8s-prod", "site-b/k8s-edge")


def test_borrador_antiguo_segun_el_ultimo_commit(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    _set_cluster_status(root, "draft")
    git_init_and_commit(root, "base")
    assert age_in_days(root, "sites/site-a/clusters/k8s-prod.yaml", LATER) > DRAFT_MAX_DAYS
    issues = scan(root, as_of=LATER)
    assert "draft-stale" in _kinds(issues)
    # Recién commiteado no molesta a nadie.
    assert scan(root, as_of=date.today()) == []
    findings = [item for item in evaluate(root, as_of=LATER) if item.id == "LIFE-001"]
    assert findings and findings[0].severity == "warning"
    assert (findings[0].site, findings[0].cluster) == ("site-a", "k8s-prod")
    assert "draft" in findings[0].message and findings[0].remediation


def test_sin_git_el_borrador_no_se_marca(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    _set_cluster_status(root, "draft")
    assert age_in_days(root, "sites/site-a/clusters/k8s-prod.yaml", LATER) is None
    assert scan(root, as_of=LATER) == []


def test_plantilla_que_nadie_usa(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(
        root / "cluster-templates" / "rke2-reserva" / "template.yaml",
        {"template_name": "rke2-reserva", "status": "template", "distro": "rke2", "charts": []},
    )
    issues = scan(root)
    assert "template-unused" in _kinds(issues)
    assert any("rke2-reserva" in issue.message for issue in issues)
    assert any("LIFE-001" == item.id for item in evaluate(root))


def test_archivo_template_que_nadie_menciona(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    (root / "values-TEMPLATE.yaml").write_text("# plantilla para clonar\n", encoding="utf-8")
    issues = [issue for issue in scan(root) if issue.kind == "template-unused"]
    assert [issue.path for issue in issues] == ["values-TEMPLATE.yaml"]
    # Si algo la menciona, deja de ser basura.
    (root / "README.md").write_text("Copia values-TEMPLATE.yaml para empezar.\n", encoding="utf-8")
    assert not [issue for issue in scan(root) if issue.kind == "template-unused"]


def test_deprecated_que_sigue_referenciado(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    path = root / "cluster-templates" / "rke2-lab" / "template.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["status"] = "deprecated"
    write_yaml(path, data)
    issues = [issue for issue in scan(root) if issue.kind == "deprecated-in-use"]
    assert issues and "site-a/k8s-prod" in issues[0].message
    assert any(item.id == "LIFE-001" and "deprecated" in item.message for item in evaluate(root))


def test_carpeta_de_capas_que_layers_yaml_no_declara(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(root / "layers" / "operacion" / "values.yaml", {"logging": {"level": "info"}})
    (root / "layers" / "operacion" / "borradores").mkdir(parents=True, exist_ok=True)
    (root / "layers" / "operacion" / "borradores" / "nota.txt").write_text("wip\n", encoding="utf-8")
    (root / "layers" / "misc").mkdir(parents=True, exist_ok=True)
    (root / "layers" / "misc" / "suelto.yaml").write_text("a: 1\n", encoding="utf-8")
    write_yaml(
        root / LAYERS_FILE,
        {
            "version": 1,
            "layers": [
                {
                    "id": "operacion",
                    "path": "layers/operacion",
                    "site": "site-a",
                    "sources": [{"id": "overlay", "dialect": "helm-values", "path": "values.yaml"}],
                }
            ],
        },
    )
    issues = [issue for issue in scan(root) if issue.kind == "layer-unreferenced"]
    messages = " ".join(issue.message for issue in issues)
    assert "layers/misc/" in messages
    assert "layers/operacion/borradores/" in messages
    assert all(issue.path == LAYERS_FILE for issue in issues)


def test_la_capa_descubierta_de_deployments_no_pide_declaracion(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(
        root / "deployments" / "k8s-prod.yaml",
        {
            "version": 1,
            "site": "site-a",
            "cluster": "k8s-prod",
            "components": [{"id": "base", "tool": "ansible", "phase": "bootstrap"}],
        },
    )
    (root / "deployments" / "inputs").mkdir(parents=True, exist_ok=True)
    (root / "deployments" / "inputs" / "versions.txt").write_text("x=1\n", encoding="utf-8")
    assert any(layer.discovered for layer in load_layers(root).layers)
    assert not [issue for issue in scan(root) if issue.kind == "layer-unreferenced"]


def test_status_en_capas_renders_y_deployments(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(root / "layers" / "operacion" / "values.yaml", {"logging": {"level": "info"}})
    write_yaml(
        root / LAYERS_FILE,
        {
            "version": 1,
            "layers": [
                {
                    "id": "operacion",
                    "path": "layers/operacion",
                    "site": "site-a",
                    "status": "canary",
                    "sources": [{"id": "overlay", "dialect": "helm-values", "path": "values.yaml"}],
                }
            ],
        },
    )
    write_yaml(
        root / "renders.yaml",
        {
            "version": 1,
            "instances": [
                {
                    "id": "pools",
                    "template": "metallb-pools",
                    "site": "site-a",
                    "cluster": "k8s-prod",
                    "status": "draft",
                }
            ],
        },
    )
    layer = next(item for item in load_layers(root).layers if item.id == "operacion")
    assert layer.status == "canary"
    entities = collect_entities(root, load_context(root))
    instance = next(item for item in entities if item.kind == "render-instance")
    assert (instance.label, instance.status) == ("pools", "draft")
    assert not [item for item in evaluate(root) if item.id == "LIFE-001"]


def test_status_desconocido_en_una_capa_es_un_error_de_layers(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    write_yaml(root / "layers" / "operacion" / "values.yaml", {"logging": {"level": "info"}})
    write_yaml(
        root / LAYERS_FILE,
        {
            "version": 1,
            "layers": [
                {
                    "id": "operacion",
                    "path": "layers/operacion",
                    "site": "site-a",
                    "status": "en-revision",
                    "sources": [{"id": "overlay", "dialect": "helm-values", "path": "values.yaml"}],
                }
            ],
        },
    )
    assert any("en-revision" in message for message in load_layers(root).errors)
