"""Modelo declarativo de despliegue (`deployments/<sitio|clúster>.yaml`).

Un repo de datos puede declarar **cómo se despliega** lo que el inventario
describe: qué componentes hay, con qué herramienta se aplican (`helm`,
`gitops`, `kubectl`, `ansible`), quién es el **controlador dueño** del recurso
(`owner`: quién reconcilia y por tanto revierte un parche manual), qué versión
se fija, qué **entradas externas** pueden pisar al repo (archivo de versión,
archivo de alcance, variable de CI) y en qué **fase** entra cada cosa
(`bootstrap`, `day-1`, `day-2`, `cutover`), con `depends_on` entre componentes
y entre fases.

Todo es opcional y de solo lectura: sin `deployments/` nada cambia. El orden
operativo que antes vivía en runbooks queda aquí como dato, y de él salen el
checklist de orden de aplicación (render `apply-checklist`) y las reglas
DEP-001 … DEP-004. Los hostnames y grupos que citan los componentes los cruza
XREF-001, porque `deployments/` entra como capa `model`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from isot.layers import LayersError, safe_rel

DEPLOYMENTS_DIR = "deployments"
YAML_SUFFIXES = (".yaml", ".yml")
TOOLS: tuple[str, ...] = ("helm", "gitops", "kubectl", "ansible")
# Controlador dueño del recurso: quién reconcilia (y revierte un cambio manual).
OWNERS: tuple[str, ...] = ("gitops", "fleet", "managedchart", "helm", "kubectl", "ansible", "manual")
PHASES: tuple[str, ...] = ("bootstrap", "day-1", "day-2", "cutover")
INPUT_KINDS: tuple[str, ...] = ("file-txt", "file-conf", "ci-var")
# Valores que no fijan nada (DEP-003).
UNPINNED: tuple[str, ...] = ("latest", "*", "main", "master", "head", "stable", "edge", "dev", "devel")
# Herramientas en las que la versión del artefacto es parte del despliegue.
VERSIONED_TOOLS: tuple[str, ...] = ("helm", "gitops")

MAX_FILES = 50
MAX_FILE_BYTES = 512 * 1024
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")


# --------------------------------------------------------------------------------------
# Modelo
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Input:
    """Entrada externa que puede pisar lo que dice el repo, con su precedencia."""

    id: str
    kind: str
    path: str | None = None  # file-txt | file-conf: archivo de este repo de datos
    name: str | None = None  # ci-var: nombre de la variable
    precedence: int | None = None  # mayor pisa a menor
    description: str | None = None

    @property
    def label(self) -> str:
        return self.path or self.name or self.id

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "path": self.path,
            "name": self.name,
            "precedence": self.precedence,
            "description": self.description,
        }


@dataclass(frozen=True)
class Component:
    id: str
    tool: str
    phase: str
    owner: str | None = None
    version: str | None = None
    release: str | None = None  # chart/release del cluster-template
    source: str | None = None  # ruta o referencia de origen (chart, values, manifiesto, playbook)
    namespace: str | None = None
    depends_on: tuple[str, ...] = ()
    inputs: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    hosts: tuple[str, ...] = ()
    groups: tuple[str, ...] = ()
    status: str | None = None
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool": self.tool,
            "phase": self.phase,
            "owner": self.owner,
            "version": self.version,
            "release": self.release,
            "source": self.source,
            "namespace": self.namespace,
            "depends_on": list(self.depends_on),
            "inputs": list(self.inputs),
            "files": list(self.files),
            "hosts": list(self.hosts),
            "groups": list(self.groups),
            "status": self.status,
            "description": self.description,
        }


@dataclass(frozen=True)
class Phase:
    id: str
    depends_on: tuple[str, ...] = ()
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "depends_on": list(self.depends_on), "description": self.description}


@dataclass
class Deployment:
    id: str
    path: str
    site: str | None = None
    cluster: str | None = None
    status: str | None = None
    description: str | None = None
    phases: list[Phase] = field(default_factory=list)
    components: list[Component] = field(default_factory=list)
    inputs: list[Input] = field(default_factory=list)

    def component(self, component_id: str) -> Component | None:
        return next((item for item in self.components if item.id == component_id), None)

    def input(self, input_id: str) -> Input | None:
        return next((item for item in self.inputs if item.id == input_id), None)

    def to_dict(self) -> dict[str, Any]:
        order, cycles = ordered_components(self)
        return {
            "id": self.id,
            "path": self.path,
            "site": self.site,
            "cluster": self.cluster,
            "status": self.status,
            "description": self.description,
            "phases": [phase.to_dict() for phase in self.phases],
            "phase_order": phase_sequence(self),
            "components": [item.to_dict() for item in self.components],
            "inputs": [item.to_dict() for item in self.inputs],
            "ordered": [item.to_dict() for item in order],
            "cycles": [list(group) for group in cycles],
            "precedence": [item.to_dict() for item in precedence_order(self)],
        }


@dataclass
class DeploymentsConfig:
    exists: bool = False
    deployments: list[Deployment] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def for_scope(self, site: str | None, cluster: str | None) -> Deployment | None:
        """El despliegue del clúster, o el del sitio si no hay uno por clúster."""
        if cluster:
            match = next(
                (item for item in self.deployments if item.site == site and item.cluster == cluster), None
            )
            if match is not None:
                return match
        return next((item for item in self.deployments if item.site == site and not item.cluster), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "exists": self.exists,
            "deployments": [item.to_dict() for item in self.deployments],
            "errors": list(self.errors),
        }


# --------------------------------------------------------------------------------------
# Carga (tolerante: acumula errores, nunca lanza)
# --------------------------------------------------------------------------------------


def load_deployments(root: Path) -> DeploymentsConfig:
    cfg = DeploymentsConfig()
    base = root / DEPLOYMENTS_DIR
    if not base.is_dir() or base.is_symlink():
        return cfg
    cfg.exists = True
    seen: set[str] = set()
    for path in sorted(base.iterdir())[:MAX_FILES]:
        if not path.is_file() or path.is_symlink() or path.suffix.lower() not in YAML_SUFFIXES:
            continue
        rel = path.relative_to(root).as_posix()
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                cfg.errors.append(f"{rel}: archivo demasiado grande")
                continue
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
            cfg.errors.append(f"{rel}: no se pudo leer ({str(exc).splitlines()[0]})")
            continue
        if data is None:
            continue
        if not isinstance(data, dict):
            cfg.errors.append(f"{rel}: debe ser un mapa YAML con components: [...]")
            continue
        deployment = _parse_deployment(root, rel, path.stem, data, cfg.errors)
        if deployment is None:
            continue
        if deployment.id in seen:
            cfg.errors.append(f"{rel}: id duplicado {deployment.id!r}")
            continue
        seen.add(deployment.id)
        cfg.deployments.append(deployment)
    cfg.deployments.sort(key=lambda item: item.id)
    return cfg


def _parse_deployment(
    root: Path, rel: str, stem: str, data: dict[str, Any], errors: list[str]
) -> Deployment | None:
    version = data.get("version", 1)
    if version != 1:
        errors.append(f"{rel}: version={version!r} no soportada (usa version: 1)")
    dep_id = _text(data.get("id")) or stem
    if not ID_RE.fullmatch(dep_id):
        errors.append(f"{rel}: id={dep_id!r} inválido (minúsculas, números, . _ -)")
        return None
    deployment = Deployment(
        id=dep_id,
        path=rel,
        site=_text(data.get("site")),
        cluster=_text(data.get("cluster")),
        status=_status(data.get("status"), f"{rel}: status", errors),
        description=_text(data.get("description")),
    )
    deployment.inputs = _parse_inputs(root, rel, data.get("inputs"), errors)
    deployment.phases = _parse_phases(rel, data.get("phases"), errors)
    deployment.components = _parse_components(root, rel, data.get("components"), errors)
    return deployment


def _parse_inputs(root: Path, rel: str, raw: Any, errors: list[str]) -> list[Input]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        errors.append(f"{rel}: inputs debe ser una lista")
        return []
    out: list[Input] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        where = f"{rel}: inputs[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{where} debe ser un mapa (id, kind, precedence)")
            continue
        input_id = _text(item.get("id")) or ""
        if not ID_RE.fullmatch(input_id):
            errors.append(f"{where}: id={item.get('id')!r} inválido")
            continue
        if input_id in seen:
            errors.append(f"{where}: id duplicado {input_id!r}")
            continue
        seen.add(input_id)
        kind = (_text(item.get("kind")) or "").lower()
        if kind not in INPUT_KINDS:
            errors.append(f"{where}: kind={item.get('kind')!r} desconocido ({', '.join(INPUT_KINDS)})")
            continue
        path = _text(item.get("path"))
        if path:
            try:
                safe_rel(root, path, where=f"{where}.path")
            except LayersError as exc:
                errors.append(str(exc))
                continue
        precedence = item.get("precedence")
        if precedence is not None:
            try:
                precedence = int(precedence)
            except (TypeError, ValueError):
                errors.append(f"{where}: precedence={item.get('precedence')!r} debe ser un entero")
                precedence = None
        out.append(
            Input(
                id=input_id,
                kind=kind,
                path=path,
                name=_text(item.get("name")),
                precedence=precedence,
                description=_text(item.get("description")),
            )
        )
    return out


def _parse_phases(rel: str, raw: Any, errors: list[str]) -> list[Phase]:
    if raw is None:
        return []
    items: list[Any]
    if isinstance(raw, list):
        items = raw
    else:
        errors.append(f"{rel}: phases debe ser una lista")
        return []
    out: list[Phase] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        where = f"{rel}: phases[{index}]"
        if isinstance(item, str):
            item = {"id": item}
        if not isinstance(item, dict):
            errors.append(f"{where} debe ser un mapa (id, depends_on) o el nombre de la fase")
            continue
        phase_id = _text(item.get("id")) or ""
        if not phase_id:
            errors.append(f"{where}: falta id")
            continue
        if phase_id in seen:
            errors.append(f"{where}: fase duplicada {phase_id!r}")
            continue
        seen.add(phase_id)
        out.append(
            Phase(
                id=phase_id,
                depends_on=_names(item.get("depends_on")),
                description=_text(item.get("description")),
            )
        )
    return out


def _parse_components(root: Path, rel: str, raw: Any, errors: list[str]) -> list[Component]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        errors.append(f"{rel}: components debe ser una lista")
        return []
    out: list[Component] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        where = f"{rel}: components[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{where} debe ser un mapa (id, tool, phase)")
            continue
        comp_id = _text(item.get("id")) or ""
        if not ID_RE.fullmatch(comp_id):
            errors.append(f"{where}: id={item.get('id')!r} inválido")
            continue
        if comp_id in seen:
            errors.append(f"{where}: id duplicado {comp_id!r}")
            continue
        seen.add(comp_id)
        tool = (_text(item.get("tool")) or "").lower()
        if tool not in TOOLS:
            errors.append(f"{where}: tool={item.get('tool')!r} desconocida ({', '.join(TOOLS)})")
            continue
        owner = (_text(item.get("owner")) or "").lower() or None
        if owner and owner not in OWNERS:
            errors.append(f"{where}: owner={item.get('owner')!r} desconocido ({', '.join(OWNERS)})")
            owner = None
        phase = (_text(item.get("phase")) or "").lower()
        if not phase:
            errors.append(f"{where}: falta phase ({' | '.join(PHASES)})")
            continue
        out.append(
            Component(
                id=comp_id,
                tool=tool,
                phase=phase,
                owner=owner,
                version=_text(item.get("version")),
                release=_text(item.get("release")),
                source=_text(item.get("source")),
                namespace=_text(item.get("namespace")),
                depends_on=_names(item.get("depends_on")),
                inputs=_names(item.get("inputs")),
                files=_parse_files(root, where, item.get("files"), errors),
                hosts=_names(item.get("hosts")),
                groups=_names(item.get("groups")),
                status=_status(item.get("status"), f"{where}: status", errors),
                description=_text(item.get("description")),
            )
        )
    return out


def _status(value: Any, where: str, errors: list[str]) -> str | None:
    from isot.lifecycle import STATUSES, parse_status

    if value is None or str(value).strip() == "":
        return None
    status = parse_status(value)
    if status is None:
        errors.append(f"{where}={value!r} desconocido ({' | '.join(STATUSES)})")
    return status


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


def _parse_files(root: Path, where: str, raw: Any, errors: list[str]) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(f"{where}: files debe ser una lista de rutas")
        return ()
    out: list[str] = []
    for index, item in enumerate(raw):
        path = _text(item)
        if not path:
            errors.append(f"{where}: files[{index}] vacío")
            continue
        try:
            safe_rel(root, path, where=f"{where}.files[{index}]")
        except LayersError as exc:
            errors.append(str(exc))
            continue
        if path not in out:
            out.append(path)
    return tuple(out)


def _names(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    items = value if isinstance(value, (list, tuple)) else [value]
    out: list[str] = []
    for item in items:
        text = _text(item)
        if text and text not in out:
            out.append(text)
    return tuple(out)


# --------------------------------------------------------------------------------------
# Orden topológico (fases y componentes)
# --------------------------------------------------------------------------------------


def _phase_rank(phase: str) -> tuple[int, str]:
    phase = phase.lower()
    return (PHASES.index(phase) if phase in PHASES else len(PHASES), phase)


def phase_sequence(deployment: Deployment) -> list[str]:
    """Fases en orden: lo declarado en `phases` (topológico) o el orden canónico."""
    declared = [phase.id for phase in deployment.phases]
    used = [item.phase for item in deployment.components]
    known = declared or sorted(set(used), key=_phase_rank)
    if not deployment.phases:
        return list(dict.fromkeys(known))
    edges = {phase.id: [dep for dep in phase.depends_on if dep in set(declared)] for phase in deployment.phases}
    order, _cycles = _kahn(edges, key=lambda item: _phase_rank(item))
    extra = [phase for phase in sorted(set(used) - set(order), key=_phase_rank)]
    return order + extra


def phase_cycles(deployment: Deployment) -> list[list[str]]:
    """Ciclos entre las fases declaradas (DEP-002)."""
    declared = {phase.id for phase in deployment.phases}
    edges = {phase.id: [dep for dep in phase.depends_on if dep in declared] for phase in deployment.phases}
    _order, cycles = _kahn(edges, key=_phase_rank)
    return cycles


def ordered_components(deployment: Deployment) -> tuple[list[Component], list[list[str]]]:
    """(componentes en orden de aplicación, ciclos detectados).

    El orden respeta `depends_on` y, a igualdad, la secuencia de fases. Los
    componentes atrapados en un ciclo se devuelven al final, en orden estable.
    """
    sequence = {phase: index for index, phase in enumerate(phase_sequence(deployment))}
    known = {item.id for item in deployment.components}
    edges = {item.id: [dep for dep in item.depends_on if dep in known] for item in deployment.components}
    by_id = {item.id: item for item in deployment.components}

    def sort_key(component_id: str) -> tuple[int, str]:
        component = by_id[component_id]
        return (sequence.get(component.phase, len(sequence)), component.id)

    order, cycles = _kahn(edges, key=sort_key)
    stuck = [item for group in cycles for item in group]
    return [by_id[item] for item in order] + [by_id[item] for item in stuck if item in by_id], cycles


def _kahn(edges: dict[str, list[str]], *, key) -> tuple[list[str], list[list[str]]]:
    """Orden topológico determinista; los nodos en ciclo salen aparte."""
    pending = {node: set(deps) for node, deps in edges.items()}
    order: list[str] = []
    while True:
        ready = sorted((node for node, deps in pending.items() if not deps), key=key)
        if not ready:
            break
        for node in ready:
            order.append(node)
            del pending[node]
        for deps in pending.values():
            deps.difference_update(ready)
    cycles = _cycles({node: sorted(deps, key=key) for node, deps in pending.items()}, key=key)
    return order, cycles


def _cycles(edges: dict[str, list[str]], *, key) -> list[list[str]]:
    """Un ciclo por grupo de nodos atascados (para el mensaje de DEP-002)."""
    remaining = dict(edges)
    out: list[list[str]] = []
    while remaining:
        start = sorted(remaining, key=key)[0]
        path: list[str] = []
        node = start
        while node in remaining and node not in path:
            path.append(node)
            node = remaining[node][0]
        cycle = path[path.index(node) :] if node in path else path
        out.append(cycle)
        for item in cycle or path:
            remaining.pop(item, None)
    return out


# --------------------------------------------------------------------------------------
# Precedencia de entradas externas
# --------------------------------------------------------------------------------------


def precedence_order(deployment: Deployment) -> list[Input]:
    """Entradas de menor a mayor precedencia (la última pisa a las anteriores)."""
    return sorted(
        deployment.inputs,
        key=lambda item: (item.precedence if item.precedence is not None else 0, item.id),
    )


def ambiguous_precedence(deployment: Deployment) -> list[str]:
    """Mensajes de precedencia ambigua: valores repetidos o entradas sin declararla."""
    out: list[str] = []
    if len(deployment.inputs) < 2:
        return out
    missing = [item.id for item in deployment.inputs if item.precedence is None]
    if missing:
        out.append(
            f"entradas sin precedence: {', '.join(sorted(missing))} "
            "(declara el orden; el valor mayor pisa al menor)"
        )
    by_value: dict[int, list[str]] = {}
    for item in deployment.inputs:
        if item.precedence is not None:
            by_value.setdefault(item.precedence, []).append(item.id)
    for value, ids in sorted(by_value.items()):
        if len(ids) > 1:
            out.append(f"precedence={value} repetida en {', '.join(sorted(ids))}")
    return out


# --------------------------------------------------------------------------------------
# Informe
# --------------------------------------------------------------------------------------


def unpinned_version(component: Component) -> str | None:
    """Motivo por el que la versión no está fijada, o None si lo está."""
    version = (component.version or "").strip()
    if not version:
        return "sin version" if component.tool in VERSIONED_TOOLS else None
    return f"version={version!r} no fija nada" if version.lower() in UNPINNED else None


def deployments_report(root: Path) -> dict[str, Any]:
    """Payload de solo lectura del modelo de despliegue de un repo de datos."""
    cfg = load_deployments(root)
    return cfg.to_dict()


def main(argv: list[str] | None = None) -> int:
    """`isot deployments`: orden de aplicación declarado en `deployments/`."""
    import argparse
    import json
    import sys

    from isot.config import add_repo_arguments, cli_resolve

    parser = argparse.ArgumentParser(
        prog="isot deployments",
        description="Modelo de despliegue (deployments/): fases, componentes en orden y entradas externas.",
    )
    add_repo_arguments(parser)
    parser.add_argument("--format", dest="fmt", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if getattr(args, "all_repos", False):
        print("error: isot deployments trabaja sobre un repositorio (usa --repo o --repo-id)", file=sys.stderr)
        return 2
    resolved = cli_resolve(args.root, args.config, repo_id=args.repo_id)
    if resolved is None:
        return 2
    report = deployments_report(resolved.repo)
    if args.fmt == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if report["errors"] else 0
    for message in report["errors"]:
        print(f"[ERROR] {message}")
    if not report["deployments"]:
        print("sin deployments/: el repo de datos no declara modelo de despliegue")
        return 1 if report["errors"] else 0
    for item in report["deployments"]:
        scope = f"{item['site'] or '-'}/{item['cluster']}" if item["cluster"] else (item["site"] or "-")
        print(f"{item['id']} ({scope}) · {item['path']}")
        for phase in item["phase_order"]:
            members = [row for row in item["ordered"] if row["phase"] == phase]
            if not members:
                continue
            print(f"  {phase}:")
            for row in members:
                version = row["version"] or "sin versión"
                owner = f" · dueño {row['owner']}" if row["owner"] else ""
                depends = f" · tras {', '.join(row['depends_on'])}" if row["depends_on"] else ""
                print(f"    - {row['id']} [{row['tool']}] {version}{owner}{depends}")
        for cycle in item["cycles"]:
            print(f"  ciclo: {' → '.join([*cycle, cycle[0]])}")
        for entry in item["precedence"]:
            print(f"  entrada {entry['id']} ({entry['kind']}): {entry['path'] or entry['name'] or '-'}")
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
