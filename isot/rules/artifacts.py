"""ART-001 y ART-002: insumos del clúster que caducan, y YAML mapeados.

Sin `artifacts:` en el clúster y sin `components[].files` no emiten nada.
El material criptográfico no se lee: solo los metadatos del inventario.
"""

from __future__ import annotations

from isot.artifacts import parse_artifacts
from isot.deployments import load_deployments
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule


def _cluster_scope(cluster: dict) -> dict:
    site = str(cluster.get("_site") or "") or None
    name = str(cluster.get("cluster_name") or cluster.get("_stem") or "")
    return {
        "entity_kind": "cluster",
        "entity_id": f"{site}/{name}" if site else name,
        "site": site,
        "cluster": name or None,
        "path": cluster.get("_path"),
        "graph_id": f"cluster:{site}:{name}" if site and name else None,
    }


@rule(
    "ART-001",
    severity="warning",
    description="Un insumo del clúster (artifacts:) está caducado, entra en la ventana de renovación, o no declara expires_on.",
    entity="cluster",
    recommendation="Actualiza expires_on tras renovar, o declara la fecha si falta. El PEM no se versiona.",
)
def rule_artifact_expiry(ctx: RuleContext) -> list[Finding]:
    spec = RULES["ART-001"]
    findings: list[Finding] = []
    for cluster in ctx.clusters:
        artifacts, errors = parse_artifacts(cluster.get("artifacts"), where=f"{cluster.get('_path')}: artifacts")
        scope = _cluster_scope(cluster)
        for message in errors:
            findings.append(emit(spec, **scope, message=message))
        for item in artifacts:
            payload = item.to_dict(as_of=ctx.as_of)
            if payload["state"] == "unknown":
                findings.append(
                    emit(
                        spec,
                        **scope,
                        message=f"{scope['entity_id']}: {item.id} ({item.kind}) no declara expires_on",
                    )
                )
            elif payload["state"] == "expired":
                findings.append(
                    emit(
                        spec,
                        **scope,
                        message=(
                            f"{scope['entity_id']}: {item.id} caducó el {item.expires_on} "
                            f"({payload['days_left']} días)"
                        ),
                    )
                )
            elif payload["state"] == "renew":
                findings.append(
                    emit(
                        spec,
                        **scope,
                        message=(
                            f"{scope['entity_id']}: {item.id} caduca el {item.expires_on} "
                            f"(quedan {payload['days_left']} días; renovar con {item.renew_before_days} de margen)"
                        ),
                    )
                )
    return findings


@rule(
    "ART-002",
    severity="warning",
    description="Un insumo cita un componente de deployments/ que no existe, o un componente mapea un YAML que no está en el repo.",
    entity="cluster",
    recommendation="Alinea used_by con los ids de deployments/ y files con rutas que existan en este repo.",
)
def rule_artifact_refs(ctx: RuleContext) -> list[Finding]:
    spec = RULES["ART-002"]
    findings: list[Finding] = []
    deployments = load_deployments(ctx.root)
    for cluster in ctx.clusters:
        artifacts, _errors = parse_artifacts(cluster.get("artifacts"), where="artifacts")
        if not artifacts:
            continue
        scope = _cluster_scope(cluster)
        site = scope["site"]
        name = scope["cluster"]
        deployment = deployments.for_scope(site, name) if site and name else None
        known = {item.id for item in deployment.components} if deployment is not None else set()
        for item in artifacts:
            for component_id in item.used_by:
                if deployment is None:
                    findings.append(
                        emit(
                            spec,
                            **scope,
                            message=(
                                f"{scope['entity_id']}: {item.id} cita used_by={component_id!r} "
                                "y el clúster no tiene deployments/"
                            ),
                        )
                    )
                elif component_id not in known:
                    findings.append(
                        emit(
                            spec,
                            **scope,
                            message=(
                                f"{scope['entity_id']}: {item.id} cita used_by={component_id!r}, "
                                f"que no está en {deployment.path}"
                            ),
                        )
                    )
    for deployment in deployments.deployments:
        site = deployment.site if deployment.site in {item.id for item in ctx.sites} else None
        cluster_name = deployment.cluster if site else None
        scope = {
            "entity_kind": "cluster" if site and cluster_name else "site",
            "entity_id": f"{site}/{cluster_name}" if site and cluster_name else (site or deployment.id),
            "site": site,
            "cluster": cluster_name,
            "path": deployment.path,
            "graph_id": f"cluster:{site}:{cluster_name}" if site and cluster_name else (f"site:{site}" if site else None),
        }
        for component in deployment.components:
            for path in component.files:
                if not (ctx.root / path).is_file():
                    findings.append(
                        emit(
                            spec,
                            **scope,
                            message=(
                                f"{deployment.id}/{component.id}: files apunta a {path}, "
                                "que no existe en el repo"
                            ),
                        )
                    )
    return findings
