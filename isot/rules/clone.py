"""CLONE-001: identificadores de otro sitio arrastrados al clonar."""

from __future__ import annotations

from isot.clone import cloned_from, scan_site
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule


@rule(
    "CLONE-001",
    severity="warning",
    description="Un sitio conserva identificadores de otro sitio (id, grupo de inventario, repo o prefijo de hostname), típico de un clon sin renombrar.",
    entity="site",
    recommendation="Renombra grupos, repos y prefijos de hostname al id de este sitio. connected_to y dci_peer no se marcan: son enlaces entre sitios, no restos de un clon.",
)
def rule_clone(ctx: RuleContext) -> list[Finding]:
    spec = RULES["CLONE-001"]
    ids = [item.id for item in ctx.sites]
    findings: list[Finding] = []
    for site in ctx.sites:
        origin = cloned_from(ctx.root, site.rel_path, ctx.topologies.get(site.id))
        for hit in scan_site(
            ctx.root,
            site_id=site.id,
            site_rel=site.rel_path,
            other_ids=ids,
            origin=origin,
        ):
            findings.append(
                emit(
                    spec,
                    entity_kind="site",
                    entity_id=site.id,
                    site=site.id,
                    path=hit.path,
                    graph_id=f"site:{site.id}",
                    message=hit.message,
                )
            )
    return findings
