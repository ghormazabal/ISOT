"""Procedimientos declarativos: `procedures/*.yaml`.

Pasos, fase, prechecks y postchecks, enlazados a componentes de
`deployments/`. Opcional: sin la carpeta no hay nada que validar.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from isot.deployments import PHASES, load_deployments
from isot.inventory import load_yaml

PROCEDURES_DIR = "procedures"
YAML_SUFFIXES = {".yaml", ".yml"}


class ProcedureError(ValueError):
    """Procedimiento ilegible."""


@dataclass
class Step:
    id: str
    title: str
    phase: str | None
    components: list[str]
    prechecks: list[str]
    postchecks: list[str]


@dataclass
class Procedure:
    id: str
    path: str
    site: str | None
    cluster: str | None
    phase: str | None
    deployment: str | None
    steps: list[Step]
    rollback: str | None = None


@dataclass
class ProcedureIssue:
    severity: str
    message: str
    path: str
    site: str | None = None
    cluster: str | None = None


def _strings(raw: Any, label: str) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        text = raw.strip()
        return [text] if text else []
    if not isinstance(raw, list):
        raise ProcedureError(f"{label} debe ser una lista de textos")
    out = []
    for item in raw:
        text = str(item or "").strip()
        if text:
            out.append(text)
    return out


def _parse_step(raw: Any, index: int, default_phase: str | None) -> Step:
    where = f"steps[{index}]"
    if not isinstance(raw, dict):
        raise ProcedureError(f"{where} debe ser un mapa")
    step_id = str(raw.get("id") or "").strip()
    title = str(raw.get("title") or "").strip()
    if not step_id or not title:
        raise ProcedureError(f"{where} necesita id y title")
    phase = str(raw.get("phase") or "").strip() or default_phase
    return Step(
        id=step_id,
        title=title,
        phase=phase,
        components=_strings(raw.get("components"), f"{where}.components"),
        prechecks=_strings(raw.get("prechecks"), f"{where}.prechecks"),
        postchecks=_strings(raw.get("postchecks"), f"{where}.postchecks"),
    )


def _parse(path: Path, root: Path) -> Procedure:
    rel = path.relative_to(root).as_posix()
    try:
        data = load_yaml(path)
    except yaml.YAMLError as exc:
        raise ProcedureError(f"YAML inválido: {str(exc).splitlines()[0]}") from exc
    if not isinstance(data, dict):
        raise ProcedureError("el archivo debe ser un mapa")
    proc_id = str(data.get("id") or path.stem).strip()
    if not proc_id:
        raise ProcedureError("no tiene id")
    phase = str(data.get("phase") or "").strip() or None
    steps_raw = data.get("steps") or []
    if not isinstance(steps_raw, list) or not steps_raw:
        raise ProcedureError("steps debe ser una lista con al menos un paso")
    steps = [_parse_step(item, index, phase) for index, item in enumerate(steps_raw)]
    rollback = str(data.get("rollback") or "").strip() or None
    return Procedure(
        id=proc_id,
        path=rel,
        site=str(data.get("site") or "").strip() or None,
        cluster=str(data.get("cluster") or "").strip() or None,
        phase=phase,
        deployment=str(data.get("deployment") or "").strip() or None,
        steps=steps,
        rollback=rollback,
    )


def load_procedures(root: Path) -> tuple[list[Procedure], list[ProcedureIssue]]:
    folder = root / PROCEDURES_DIR
    found: list[Procedure] = []
    issues: list[ProcedureIssue] = []
    if not folder.is_dir() or folder.is_symlink():
        return found, issues
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.suffix.lower() not in YAML_SUFFIXES:
            continue
        if path.name.startswith("_"):
            continue
        try:
            found.append(_parse(path, root))
        except ProcedureError as exc:
            rel = path.relative_to(root).as_posix()
            issues.append(ProcedureIssue("error", f"{rel}: {exc}", rel))
    return found, issues


def check_procedures(root: Path, procedures: list[Procedure], known_sites: set[str]) -> list[ProcedureIssue]:
    """Referencias rotas: sitio, clúster, fase y componentes de deployments/."""
    from isot.inventory import load_clusters

    cfg = load_deployments(root)
    by_id = {item.id: item for item in cfg.deployments}
    issues: list[ProcedureIssue] = []
    clusters = None

    def cluster_names(site: str) -> set[str]:
        nonlocal clusters
        if clusters is None:
            from isot.inventory import load_catalog

            clusters = load_clusters(root, load_catalog(root)[0])
        return {
            str(item.get("cluster_name") or item.get("_stem") or "")
            for item in clusters
            if str(item.get("_site") or "") == site
        }

    for proc in procedures:
        if proc.site and proc.site not in known_sites:
            issues.append(
                ProcedureIssue(
                    "error",
                    f"{proc.path}: el sitio {proc.site} no existe",
                    proc.path,
                    proc.site,
                    proc.cluster,
                )
            )
        if proc.site and proc.cluster and proc.site in known_sites and proc.cluster not in cluster_names(proc.site):
            issues.append(
                ProcedureIssue(
                    "error",
                    f"{proc.path}: el clúster {proc.site}/{proc.cluster} no existe",
                    proc.path,
                    proc.site,
                    proc.cluster,
                )
            )
        deployment = None
        if proc.deployment:
            deployment = by_id.get(proc.deployment)
            if deployment is None:
                issues.append(
                    ProcedureIssue(
                        "error",
                        f"{proc.path}: deployment {proc.deployment!r} no existe en deployments/",
                        proc.path,
                        proc.site,
                        proc.cluster,
                    )
                )
        elif proc.site:
            matches = [
                item
                for item in cfg.deployments
                if item.site == proc.site and (not proc.cluster or item.cluster in (None, proc.cluster))
            ]
            deployment = matches[0] if len(matches) == 1 else None
        known_phases = set(PHASES)
        component_ids: set[str] = set()
        if deployment is not None:
            known_phases |= {item.id for item in deployment.phases}
            component_ids = {item.id for item in deployment.components}
        phases = [proc.phase] if proc.phase else []
        phases.extend(step.phase for step in proc.steps if step.phase)
        for phase in phases:
            if phase not in known_phases:
                issues.append(
                    ProcedureIssue(
                        "error",
                        f"{proc.path}: la fase {phase!r} no está en el despliegue ni es una fase canónica "
                        f"({', '.join(PHASES)})",
                        proc.path,
                        proc.site,
                        proc.cluster,
                    )
                )
        cited: list[str] = []
        for step in proc.steps:
            cited.extend(step.components)
        if cited and deployment is None:
            issues.append(
                ProcedureIssue(
                    "error",
                    f"{proc.path}: cita componentes ({', '.join(cited)}) pero no hay un deployments/ contra el que validarlos",
                    proc.path,
                    proc.site,
                    proc.cluster,
                )
            )
        else:
            for name in cited:
                if name not in component_ids:
                    issues.append(
                        ProcedureIssue(
                            "error",
                            f"{proc.path}: el componente {name!r} no está en el despliegue "
                            f"{deployment.id if deployment else ''}".rstrip(),
                            proc.path,
                            proc.site,
                            proc.cluster,
                        )
                    )
    return issues
