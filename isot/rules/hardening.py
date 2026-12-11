"""HARD-001: syslog y NTP del hardening contra topology.services.

Solo corre si el sitio tiene `sites/<sitio>/hardening/vars.yaml` o una fuente
ansible-vars de layers.yaml que sea un vars.yaml. Sin canónico en la topología
no se inventa nada.
"""

from __future__ import annotations

from isot.hardening import compare_services, load_hardening
from isot.layers import SERVICE_KEYS
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule


def _canonical(ctx: RuleContext, site: str) -> dict[str, list[str]]:
    from isot.layers import canonical_from_context

    canon = canonical_from_context(ctx)
    return {key: canon.services(key, site) for key in SERVICE_KEYS}


@rule(
    "HARD-001",
    severity="warning",
    description="Las vars de hardening del sitio (syslog o NTP) no coinciden con topology.services, o el archivo es ilegible.",
    entity="site",
    recommendation="Alinea syslog y NTP de sites/<sitio>/hardening/vars.yaml (o de la capa ansible-vars) con topology.services. No pongas secretos en esas vars.",
)
def rule_hardening(ctx: RuleContext) -> list[Finding]:
    spec = RULES["HARD-001"]
    docs, issues = load_hardening(ctx.root, ctx.sites)
    known = {item.id for item in ctx.sites}
    findings: list[Finding] = []
    for issue in issues:
        site = issue.site if issue.site in known else None
        findings.append(
            emit(
                spec,
                entity_kind="site",
                entity_id=site or issue.site or "hardening",
                site=site,
                path=issue.path,
                graph_id=f"site:{site}" if site else None,
                severity=issue.severity,
                message=issue.message,
            )
        )
    for doc in docs:
        site = doc.site if doc.site in known else None
        for message in compare_services(doc, _canonical(ctx, doc.site)):
            findings.append(
                emit(
                    spec,
                    entity_kind="site",
                    entity_id=site or doc.site,
                    site=site,
                    path=doc.path,
                    graph_id=f"site:{site}" if site else None,
                    message=f"{doc.path}: {message}",
                )
            )
    return findings
