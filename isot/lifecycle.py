"""Ciclo de vida de los archivos del repo de datos (`status`) e higiene.

`status` es un campo **opcional** que se puede declarar en un clúster, un
cluster-template, un template de render, una instancia de `renders.yaml`, una
capa de `layers.yaml` o un `deployments/<id>.yaml` (y sus componentes):

| status | significado |
|---|---|
| `template` | plantilla para clonar; no es despliegue real |
| `draft` | borrador en curso |
| `active` | en uso (lo mismo que no declarar nada) |
| `canary` | variante en validación (un lote, un nodo) |
| `deprecated` | se va a retirar; no debería quedar referenciado |

De ahí sale la regla de higiene LIFE-001: borradores antiguos (por la fecha
del último commit del archivo, si hay git), plantillas (`status: template` o
archivos `*-TEMPLATE.*`) que nadie usa, `deprecated` aún referenciado y
carpetas de capas que `layers.yaml` no declara.

Todo es tolerante: sin `status` ni git, la regla no inventa nada.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

STATUSES: tuple[str, ...] = ("template", "draft", "active", "canary", "deprecated")
# Antigüedad a partir de la cual un borrador se marca (días desde su último commit).
DRAFT_MAX_DAYS = 90
TEMPLATE_NAME_RE = re.compile(r"-TEMPLATE(?:\.[A-Za-z0-9._-]+)?$")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", ".mypy_cache", ".pytest_cache"}
MAX_SCAN_FILES = 2000
MAX_SCAN_BYTES = 512 * 1024
TEXT_SUFFIXES = {
    ".yaml",
    ".yml",
    ".json",
    ".md",
    ".txt",
    ".conf",
    ".cfg",
    ".ini",
    ".env",
    ".toml",
    ".sh",
    ".py",
    ".j2",
    ".tpl",
    ".properties",
}


def parse_status(value: Any) -> str | None:
    """Normaliza `status`; None si está vacío o no es uno de los valores conocidos."""
    text = str(value or "").strip().lower()
    return text if text in STATUSES else None


@dataclass(frozen=True)
class LifecycleIssue:
    kind: str  # draft-stale | template-unused | deprecated-in-use | layer-unreferenced
    message: str
    path: str
    entity_kind: str = "site"
    entity_id: str = ""
    site: str | None = None
    cluster: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "message": self.message,
            "path": self.path,
            "entity_kind": self.entity_kind,
            "entity_id": self.entity_id,
            "site": self.site,
            "cluster": self.cluster,
        }


# --------------------------------------------------------------------------------------
# Fecha del último commit (tolerante: sin git no se inventa nada)
# --------------------------------------------------------------------------------------


def last_commit_date(root: Path, rel: str) -> date | None:
    from isot.gitdiff import git

    if not rel:
        return None
    proc = git(root, ["log", "-1", "--format=%cI", "--", rel])
    if proc.returncode != 0:
        return None
    text = proc.stdout.decode("utf-8", "replace").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def age_in_days(root: Path, rel: str, as_of: date) -> int | None:
    committed = last_commit_date(root, rel)
    if committed is None:
        return None
    return (as_of - committed).days


# --------------------------------------------------------------------------------------
# Inventario de entidades con status
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Entity:
    """Algo del repo de datos que puede declarar `status`."""

    kind: str  # cluster | template | render-template | render-instance | layer | deployment | component
    label: str
    path: str
    status: str | None
    site: str | None = None
    cluster: str | None = None
    used_by: tuple[str, ...] = ()

    @property
    def used(self) -> bool:
        return bool(self.used_by)


def collect_entities(root: Path, ctx: Any) -> list[Entity]:
    """Clústeres, templates, renders, capas y despliegues con su `status` y su uso."""
    out: list[Entity] = []
    users: dict[str, list[str]] = {}
    for cluster in ctx.clusters:
        site = str(cluster.get("_site") or "")
        name = str(cluster.get("cluster_name") or cluster.get("_stem") or "")
        ref = str(cluster.get("template_ref") or "").strip()
        if ref:
            users.setdefault(ref.split("/")[-1], []).append(f"{site}/{name}")
        out.append(
            Entity(
                kind="cluster",
                label=f"{site}/{name}",
                path=str(cluster.get("_path") or ""),
                status=parse_status(cluster.get("status")),
                site=site,
                cluster=name,
            )
        )
    for doc in ctx.templates:
        name = str(doc.get("template_name") or doc.get("_stem") or "")
        site = str(doc.get("_site") or "") or None
        out.append(
            Entity(
                kind="template",
                label=name,
                path=str(doc.get("_path") or ""),
                status=parse_status(doc.get("status")),
                site=site if site != "global" else None,
                used_by=tuple(sorted(users.get(name, []))),
            )
        )
    out.extend(_render_entities(root))
    out.extend(_layer_entities(root))
    out.extend(_deployment_entities(root))
    return out


def _render_entities(root: Path) -> list[Entity]:
    from isot.renders import list_templates, load_render_config

    cfg = load_render_config(root)
    instances: dict[str, list[str]] = {}
    out: list[Entity] = []
    for instance in cfg.instances:
        if instance.enabled:
            instances.setdefault(instance.template, []).append(instance.id)
    for instance in cfg.instances:
        out.append(
            Entity(
                kind="render-instance",
                label=instance.id,
                path=instance.source,
                status=parse_status(instance.status),
                site=instance.site,
                cluster=instance.cluster,
            )
        )
    for template in list_templates(root):
        if template.source != "repo":
            continue
        out.append(
            Entity(
                kind="render-template",
                label=template.id,
                path=f"{template.path}/template.yaml",
                status=parse_status(template.spec.get("status")),
                used_by=tuple(sorted(instances.get(template.id, []))),
            )
        )
    return out


def _layer_entities(root: Path) -> list[Entity]:
    from isot.layers import LAYERS_FILE, load_layers

    out: list[Entity] = []
    for layer in load_layers(root).layers:
        out.append(
            Entity(
                kind="layer",
                label=layer.id,
                path=layer.path or LAYERS_FILE,
                status=parse_status(layer.status),
                site=layer.site,
                cluster=layer.cluster,
                used_by=tuple(source.id for source in layer.sources),
            )
        )
    return out


def _deployment_entities(root: Path) -> list[Entity]:
    from isot.deployments import load_deployments

    out: list[Entity] = []
    for deployment in load_deployments(root).deployments:
        out.append(
            Entity(
                kind="deployment",
                label=deployment.id,
                path=deployment.path,
                status=deployment.status,
                site=deployment.site,
                cluster=deployment.cluster,
                used_by=tuple(item.id for item in deployment.components),
            )
        )
        referenced: dict[str, list[str]] = {}
        for component in deployment.components:
            for dep in component.depends_on:
                referenced.setdefault(dep, []).append(component.id)
        for component in deployment.components:
            out.append(
                Entity(
                    kind="component",
                    label=f"{deployment.id}/{component.id}",
                    path=deployment.path,
                    status=component.status,
                    site=deployment.site,
                    cluster=deployment.cluster,
                    used_by=tuple(sorted(referenced.get(component.id, []))),
                )
            )
    return out


# --------------------------------------------------------------------------------------
# Higiene (LIFE-001)
# --------------------------------------------------------------------------------------

KIND_LABELS = {
    "cluster": "clúster",
    "template": "cluster-template",
    "render-template": "template de render",
    "render-instance": "instancia de render",
    "layer": "capa",
    "deployment": "despliegue",
    "component": "componente",
}


def scan(root: Path, *, as_of: date | None = None, ctx: Any | None = None) -> list[LifecycleIssue]:
    """Problemas de ciclo de vida del repo de datos (lo que mira LIFE-001)."""
    if ctx is None:
        from isot.rules.context import load_context

        ctx = load_context(root, as_of=as_of)
    moment = as_of or getattr(ctx, "as_of", None) or date.today()
    entities = collect_entities(root, ctx)
    out: list[LifecycleIssue] = []
    out.extend(_stale_drafts(root, entities, moment))
    out.extend(_unused_templates(root, entities))
    out.extend(_deprecated_in_use(entities))
    out.extend(_unreferenced_layer_dirs(root))
    out.sort(key=lambda item: (item.kind, item.path, item.message))
    return out


def _entity_issue(kind: str, entity: Entity, message: str) -> LifecycleIssue:
    entity_kind = "cluster" if entity.cluster and entity.site else "site"
    return LifecycleIssue(
        kind=kind,
        message=message,
        path=entity.path,
        entity_kind=entity_kind,
        entity_id=f"{entity.site}/{entity.cluster}" if entity_kind == "cluster" else (entity.site or entity.label),
        site=entity.site,
        cluster=entity.cluster if entity.site else None,
    )


def _stale_drafts(root: Path, entities: Iterable[Entity], as_of: date) -> list[LifecycleIssue]:
    out: list[LifecycleIssue] = []
    for entity in entities:
        if entity.status != "draft" or not entity.path:
            continue
        age = age_in_days(root, entity.path, as_of)
        if age is None or age <= DRAFT_MAX_DAYS:
            continue
        label = KIND_LABELS.get(entity.kind, entity.kind)
        out.append(
            _entity_issue(
                "draft-stale",
                entity,
                f"{label} {entity.label}: status draft desde hace {age} días (más de {DRAFT_MAX_DAYS}); "
                "pásalo a active o bórralo",
            )
        )
    return out


def _unused_templates(root: Path, entities: Iterable[Entity]) -> list[LifecycleIssue]:
    out: list[LifecycleIssue] = []
    for entity in entities:
        if entity.status != "template" or entity.kind not in {"template", "render-template"}:
            continue
        if entity.used:
            continue
        label = KIND_LABELS.get(entity.kind, entity.kind)
        out.append(
            _entity_issue(
                "template-unused",
                entity,
                f"{label} {entity.label}: status template y nadie lo usa; bórralo o documenta para qué queda",
            )
        )
    for rel, mentioned in _template_named_files(root).items():
        if mentioned:
            continue
        out.append(
            LifecycleIssue(
                kind="template-unused",
                message=f"{rel}: archivo *-TEMPLATE.* que ningún archivo del repo menciona",
                path=rel,
            )
        )
    return out


def _deprecated_in_use(entities: Iterable[Entity]) -> list[LifecycleIssue]:
    out: list[LifecycleIssue] = []
    for entity in entities:
        if entity.status != "deprecated" or not entity.used:
            continue
        label = KIND_LABELS.get(entity.kind, entity.kind)
        users = ", ".join(entity.used_by[:5])
        if len(entity.used_by) > 5:
            users += f", … (+{len(entity.used_by) - 5})"
        out.append(
            _entity_issue(
                "deprecated-in-use",
                entity,
                f"{label} {entity.label}: status deprecated y sigue referenciado por {users}",
            )
        )
    return out


def _unreferenced_layer_dirs(root: Path) -> list[LifecycleIssue]:
    """Carpetas dentro de una capa (o de `layers/`) que `layers.yaml` no declara."""
    from isot.layers import LAYERS_FILE, load_layers

    cfg = load_layers(root)
    # Las capas descubiertas (p.ej. `deployments/`) no se declaran en layers.yaml.
    layers = [layer for layer in cfg.layers if not layer.discovered]
    if not layers:
        return []
    declared = {layer.path for layer in layers if layer.path}
    covered = {source.path for source in cfg.sources}
    out: list[LifecycleIssue] = []
    parents = {path.rsplit("/", 1)[0] for path in declared if "/" in path}
    for parent in sorted(parents):
        for child in _child_dirs(root, parent):
            if child in declared or any(child.startswith(item + "/") for item in declared):
                continue
            out.append(
                LifecycleIssue(
                    kind="layer-unreferenced",
                    message=f"{child}/: carpeta junto a las capas que {LAYERS_FILE} no declara como capa",
                    path=LAYERS_FILE,
                )
            )
    for layer in layers:
        if not layer.path or not layer.sources:
            continue
        for child in _child_dirs(root, layer.path):
            if any(child == item or child.startswith(item + "/") or item.startswith(child + "/") for item in covered):
                continue
            out.append(
                LifecycleIssue(
                    kind="layer-unreferenced",
                    message=(
                        f"{child}/: carpeta de la capa {layer.id} que ninguna fuente de "
                        f"{LAYERS_FILE} declara"
                    ),
                    path=LAYERS_FILE,
                    site=layer.site,
                    cluster=layer.cluster,
                    entity_kind="cluster" if layer.site and layer.cluster else "site",
                    entity_id=(
                        f"{layer.site}/{layer.cluster}" if layer.site and layer.cluster else (layer.site or layer.id)
                    ),
                )
            )
    return out


def _child_dirs(root: Path, rel: str) -> list[str]:
    base = root / rel
    if not base.is_dir() or base.is_symlink():
        return []
    out = []
    for child in sorted(base.iterdir()):
        if not child.is_dir() or child.is_symlink() or child.name.startswith(".") or child.name in SKIP_DIRS:
            continue
        out.append(child.relative_to(root).as_posix())
    return out


def _template_named_files(root: Path) -> dict[str, bool]:
    """`{ruta de un *-TEMPLATE.*: lo menciona algún otro archivo}`."""
    candidates: dict[str, bool] = {}
    texts: list[tuple[str, str]] = []
    count = 0
    for path in sorted(root.rglob("*")):
        if count >= MAX_SCAN_FILES:
            break
        rel_parts = path.relative_to(root).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        if not path.is_file() or path.is_symlink():
            continue
        count += 1
        rel = path.relative_to(root).as_posix()
        if TEMPLATE_NAME_RE.search(path.name) or TEMPLATE_NAME_RE.search(path.stem):
            candidates[rel] = False
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            if path.stat().st_size > MAX_SCAN_BYTES:
                continue
            texts.append((rel, path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
    for rel in candidates:
        name = rel.rsplit("/", 1)[-1]
        stem = name.rsplit(".", 1)[0]
        for other, text in texts:
            if other == rel:
                continue
            if name in text or stem in text:
                candidates[rel] = True
                break
    return candidates
