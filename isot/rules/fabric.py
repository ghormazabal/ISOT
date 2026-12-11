"""FAB-001 … FAB-003: modelo opcional `sites/<sitio>/fabric/`.

Sin esa carpeta no emiten nada.
"""

from __future__ import annotations

from isot.fabric import check_fabric, load_fabrics, topology_vlans
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule

_CODES = {
    "format": "FAB-001",
    "duplicate-vni": "FAB-001",
    "unknown-vlan": "FAB-002",
    "private-asn": "FAB-003",
}


def _config(ctx: RuleContext):
    cached = getattr(ctx, "_fabric_config", None)
    if cached is None:
        cached = load_fabrics(ctx.root, ctx.sites)
        setattr(ctx, "_fabric_config", cached)
    return cached


def _emit_code(ctx: RuleContext, code: str) -> list[Finding]:
    spec = RULES[_CODES[code]]
    cfg = _config(ctx)
    findings: list[Finding] = []
    known = {item.id for item in ctx.sites}
    for issue in cfg.issues:
        if issue.code != code:
            continue
        site = issue.site if issue.site in known else None
        findings.append(
            emit(
                spec,
                entity_kind="site",
                entity_id=site or issue.site or "fabric",
                site=site,
                path=issue.path,
                graph_id=f"site:{site}" if site else None,
                severity=issue.severity,
                message=issue.message,
            )
        )
    for fabric in cfg.fabrics:
        vlans = topology_vlans(ctx.topologies.get(fabric.site))
        for issue in check_fabric(fabric, vlans):
            if issue.code != code:
                continue
            site = fabric.site if fabric.site in known else None
            findings.append(
                emit(
                    spec,
                    entity_kind="site",
                    entity_id=site or fabric.site,
                    site=site,
                    path=issue.path,
                    graph_id=f"site:{site}" if site else None,
                    severity=issue.severity,
                    message=issue.message,
                )
            )
    return findings


@rule(
    "FAB-001",
    severity="error",
    description="El fabric del sitio declara un VNI duplicado o un archivo sites/<sitio>/fabric/ ilegible.",
    entity="site",
    recommendation="Deja un solo mapeo por VNI y corrige el YAML de sites/<sitio>/fabric/.",
)
def rule_fabric_vni(ctx: RuleContext) -> list[Finding]:
    return _emit_code(ctx, "duplicate-vni") + _emit_code(ctx, "format")


@rule(
    "FAB-002",
    severity="error",
    description="Un mapeo VXLAN/VNI cita una VLAN que no está en la topología del sitio.",
    entity="site",
    recommendation="Agrega la VLAN a topology/index.yaml o corrige el mapeo en sites/<sitio>/fabric/.",
)
def rule_fabric_vlan(ctx: RuleContext) -> list[Finding]:
    return _emit_code(ctx, "unknown-vlan")


@rule(
    "FAB-003",
    severity="warning",
    description="Un ASN de rol del fabric (o un peer con private: true) está fuera del rango privado (RFC 6996).",
    entity="site",
    recommendation="Usa un ASN privado (64512-65534 o 4200000000-4294967294) o declara private: false si el ASN es público a propósito.",
)
def rule_fabric_asn(ctx: RuleContext) -> list[Finding]:
    return _emit_code(ctx, "private-asn")
