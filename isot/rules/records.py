"""EVI-001 y PROC-001: punteros de evidencia y procedimientos declarativos.

Sin `evidence/index.yaml` ni `procedures/` no emiten nada.
"""

from __future__ import annotations

from isot.evidence import load_evidence
from isot.procedures import check_procedures, load_procedures
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule


@rule(
    "EVI-001",
    severity="warning",
    description="El índice de evidencias (evidence/index.yaml) es ilegible o su report apunta dentro del repo en vez de a una URL o ruta externa.",
    entity="site",
    recommendation="Deja en evidence/index.yaml solo el puntero (commit, fecha, herramienta, URL o ruta externa, resultado). El reporte no se versiona.",
)
def rule_evidence(ctx: RuleContext) -> list[Finding]:
    spec = RULES["EVI-001"]
    cfg = load_evidence(ctx.root)
    known = {item.id for item in ctx.sites}
    findings: list[Finding] = []
    for issue in cfg.issues:
        site = issue.site if issue.site in known else None
        findings.append(
            emit(
                spec,
                entity_kind="site",
                entity_id=site or issue.site or "evidence",
                site=site,
                path=issue.path,
                graph_id=f"site:{site}" if site else None,
                severity=issue.severity,
                message=issue.message,
            )
        )
    return findings


@rule(
    "PROC-001",
    severity="error",
    description="Un procedimiento (procedures/*.yaml) cita un sitio, clúster, fase o componente de deployments/ que no existe, o el archivo es ilegible.",
    entity="site",
    recommendation="Alinea el procedimiento con un deployments/<id>.yaml: fase canónica o declarada, y components que existan.",
)
def rule_procedures(ctx: RuleContext) -> list[Finding]:
    spec = RULES["PROC-001"]
    procedures, issues = load_procedures(ctx.root)
    known = {item.id for item in ctx.sites}
    findings: list[Finding] = []
    for issue in issues + check_procedures(ctx.root, procedures, known):
        site = issue.site if issue.site in known else None
        cluster = issue.cluster if site else None
        findings.append(
            emit(
                spec,
                entity_kind="cluster" if site and cluster else "site",
                entity_id=f"{site}/{cluster}" if site and cluster else (site or "procedures"),
                site=site,
                cluster=cluster,
                path=issue.path,
                graph_id=f"cluster:{site}:{cluster}" if site and cluster else (f"site:{site}" if site else None),
                severity=issue.severity,
                message=issue.message,
            )
        )
    return findings
