"""Reglas del modelo de despliegue (`deployments/<sitio|clúster>.yaml`).

Solo se activan si el repo de datos declara la carpeta `deployments/`. Sin
ella no emiten nada: lo que no está declarado no se inventa.

- `DEP-001`: referencia rota (sitio, clúster, fase, componente o release que no
  existe) y errores de formato del archivo.
- `DEP-002`: ciclo de dependencias entre componentes o entre fases.
- `DEP-003`: componente sin versión fijada (o `latest`).
- `DEP-004`: entrada externa inexistente o precedencia ambigua.

Los hostnames y grupos que citan los componentes los cruza XREF-001, porque
`deployments/` se lee además como capa `model`.
"""

from __future__ import annotations

from typing import Any

from isot.deployments import (
    PHASES,
    Deployment,
    DeploymentsConfig,
    ambiguous_precedence,
    load_deployments,
    ordered_components,
    phase_cycles,
    phase_sequence,
    unpinned_version,
)
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule

MAX_FINDINGS = 50


def _config(ctx: RuleContext) -> DeploymentsConfig:
    cached = getattr(ctx, "_deployments_config", None)
    if cached is None:
        cached = load_deployments(ctx.root)
        setattr(ctx, "_deployments_config", cached)
    return cached


def _scope(ctx: RuleContext, deployment: Deployment) -> dict[str, Any]:
    """Entidad, sitio, clúster y nodo del grafo a los que se atribuye un hallazgo."""
    site = deployment.site if deployment.site in {item.id for item in ctx.sites} else None
    cluster = deployment.cluster if site else None
    return {
        "entity_kind": "cluster" if site and cluster else "site",
        "entity_id": f"{site}/{cluster}" if site and cluster else (site or deployment.id),
        "site": site,
        "cluster": cluster,
        "path": deployment.path,
        "graph_id": f"cluster:{site}:{cluster}" if site and cluster else (f"site:{site}" if site else None),
    }


def _cluster_of(ctx: RuleContext, deployment: Deployment) -> dict[str, Any] | None:
    for cluster in ctx.clusters:
        if str(cluster.get("_site") or "") != (deployment.site or ""):
            continue
        name = str(cluster.get("cluster_name") or cluster.get("_stem") or "")
        if name == deployment.cluster:
            return cluster
    return None


def _releases(ctx: RuleContext, cluster: dict[str, Any] | None) -> set[str] | None:
    """Releases del cluster-template del clúster; None si no se puede saber."""
    if cluster is None:
        return None
    template = ctx.template_for(cluster)
    if template is None:
        return None
    from isot.helm import charts_from_doc

    charts = charts_from_doc(template)
    return {item["name"] for item in charts} if charts else None


@rule(
    "DEP-001",
    severity="error",
    description="El modelo de despliegue cita algo que no existe: sitio, clúster, fase, componente de `depends_on` o release del cluster-template (o el archivo tiene un error de formato).",
    entity="cluster",
    recommendation="Corrige la referencia en deployments/<id>.yaml, o declara la entidad que falta en el inventario. Un `depends_on` hacia una fase posterior hay que reordenarlo.",
)
def rule_deployment_refs(ctx: RuleContext) -> list[Finding]:
    spec = RULES["DEP-001"]
    cfg = _config(ctx)
    findings: list[Finding] = []
    for message in cfg.errors:
        findings.append(
            emit(spec, entity_kind="site", entity_id="deployments", message=message, path=message.split(":")[0])
        )
    known_sites = {item.id for item in ctx.sites}
    for deployment in cfg.deployments:
        scope = _scope(ctx, deployment)
        if deployment.site and deployment.site not in known_sites:
            findings.append(
                emit(spec, **scope, message=f"{deployment.id}: site={deployment.site!r} no existe en el inventario")
            )
            continue
        cluster = _cluster_of(ctx, deployment) if deployment.cluster else None
        if deployment.cluster and cluster is None:
            findings.append(
                emit(
                    spec,
                    **{
                        **scope,
                        "entity_kind": "site",
                        "entity_id": deployment.site or deployment.id,
                        "cluster": None,
                        "graph_id": f"site:{deployment.site}" if deployment.site else None,
                    },
                    message=f"{deployment.id}: cluster={deployment.cluster!r} no existe en {deployment.site or 'el inventario'}",
                )
            )
        releases = _releases(ctx, cluster)
        sequence = {phase: index for index, phase in enumerate(phase_sequence(deployment))}
        declared_phases = {phase.id for phase in deployment.phases}
        ids = {item.id for item in deployment.components}
        for component in deployment.components:
            label = f"{deployment.id}/{component.id}"
            if component.phase not in PHASES and component.phase not in declared_phases:
                findings.append(
                    emit(
                        spec,
                        **scope,
                        message=(
                            f"{label}: phase={component.phase!r} no es una fase conocida "
                            f"({' | '.join(PHASES)}) ni está declarada en phases"
                        ),
                    )
                )
            for dep in component.depends_on:
                if dep not in ids:
                    findings.append(
                        emit(spec, **scope, message=f"{label}: depends_on={dep!r} no es un componente de {deployment.id}")
                    )
                    continue
                other = deployment.component(dep)
                if other is None:
                    continue
                here = sequence.get(component.phase, len(sequence))
                there = sequence.get(other.phase, len(sequence))
                if there > here:
                    findings.append(
                        emit(
                            spec,
                            severity="warning",
                            **scope,
                            message=(
                                f"{label} ({component.phase}) depende de {dep} ({other.phase}), "
                                "que va en una fase posterior"
                            ),
                        )
                    )
            if component.release and releases is not None and component.release not in releases:
                findings.append(
                    emit(
                        spec,
                        **scope,
                        message=(
                            f"{label}: release={component.release!r} no es un chart del "
                            f"cluster-template de {deployment.site}/{deployment.cluster}"
                        ),
                    )
                )
    return findings[:MAX_FINDINGS]


@rule(
    "DEP-002",
    severity="error",
    description="Ciclo de dependencias en el modelo de despliegue: componentes (o fases) que se esperan entre sí y no se pueden ordenar.",
    entity="cluster",
    recommendation="Rompe el ciclo: quita un depends_on o mueve uno de los componentes a otra fase.",
)
def rule_deployment_cycles(ctx: RuleContext) -> list[Finding]:
    spec = RULES["DEP-002"]
    findings: list[Finding] = []
    for deployment in _config(ctx).deployments:
        scope = _scope(ctx, deployment)
        _order, cycles = ordered_components(deployment)
        for cycle in cycles:
            findings.append(
                emit(
                    spec,
                    **scope,
                    message=f"{deployment.id}: ciclo de dependencias entre componentes: {' → '.join([*cycle, cycle[0]])}",
                )
            )
        for cycle in phase_cycles(deployment):
            findings.append(
                emit(
                    spec,
                    **scope,
                    message=f"{deployment.id}: ciclo entre fases: {' → '.join([*cycle, cycle[0]])}",
                )
            )
    return findings


@rule(
    "DEP-003",
    severity="warning",
    description="Componente del modelo de despliegue sin versión fijada (vacía, `latest`, `main`…): el despliegue no es reproducible.",
    entity="cluster",
    recommendation="Fija `version` con la versión concreta del chart o de la imagen que se aplica.",
)
def rule_deployment_versions(ctx: RuleContext) -> list[Finding]:
    spec = RULES["DEP-003"]
    findings: list[Finding] = []
    for deployment in _config(ctx).deployments:
        scope = _scope(ctx, deployment)
        for component in deployment.components:
            reason = unpinned_version(component)
            if reason is None:
                continue
            findings.append(
                emit(
                    spec,
                    **scope,
                    message=f"{deployment.id}/{component.id} ({component.tool}): {reason}",
                )
            )
    return findings


@rule(
    "DEP-004",
    severity="warning",
    description="Entrada externa del modelo de despliegue que no existe (id sin declarar, archivo ausente) o cuya precedencia es ambigua.",
    entity="cluster",
    recommendation="Declara la entrada en `inputs` con su `path`/`name` y un `precedence` distinto por entrada (el mayor pisa al menor).",
)
def rule_deployment_inputs(ctx: RuleContext) -> list[Finding]:
    spec = RULES["DEP-004"]
    findings: list[Finding] = []
    for deployment in _config(ctx).deployments:
        scope = _scope(ctx, deployment)
        declared = {item.id for item in deployment.inputs}
        for component in deployment.components:
            for name in component.inputs:
                if name not in declared:
                    findings.append(
                        emit(
                            spec,
                            **scope,
                            message=(
                                f"{deployment.id}/{component.id}: inputs={name!r} no está declarado en "
                                f"inputs de {deployment.path}"
                            ),
                        )
                    )
        for item in deployment.inputs:
            findings.extend(_input_findings(ctx, deployment, item, scope, spec))
        for message in ambiguous_precedence(deployment):
            findings.append(emit(spec, **scope, message=f"{deployment.id}: precedencia ambigua: {message}"))
    return findings


def _input_findings(
    ctx: RuleContext, deployment: Deployment, item: Any, scope: dict[str, Any], spec: Any
) -> list[Finding]:
    if item.kind == "ci-var":
        if item.name:
            return []
        return [
            emit(
                spec,
                **scope,
                message=f"{deployment.id}: la entrada {item.id} (ci-var) no declara el nombre de la variable",
            )
        ]
    if not item.path:
        return [
            emit(spec, **scope, message=f"{deployment.id}: la entrada {item.id} ({item.kind}) no declara path")
        ]
    if not (ctx.root / item.path).is_file():
        return [
            emit(
                spec,
                **scope,
                message=f"{deployment.id}: la entrada {item.id} apunta a {item.path}, que no existe en el repo",
            )
        ]
    return []
