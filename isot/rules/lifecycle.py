"""LIFE-001: higiene del ciclo de vida (`status`) del repositorio de datos.

Solo habla de lo que el repo declara: borradores (`status: draft`) con más de
`DRAFT_MAX_DAYS` días desde su último commit, plantillas (`status: template` o
archivos `*-TEMPLATE.*`) que nadie usa, entidades `deprecated` todavía
referenciadas y carpetas de capas que `layers.yaml` no declara.
"""

from __future__ import annotations

from isot.lifecycle import DRAFT_MAX_DAYS, scan
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule

MAX_FINDINGS = 50


@rule(
    "LIFE-001",
    severity="warning",
    description=(
        "Higiene del ciclo de vida: borrador (`status: draft`) con más de "
        f"{DRAFT_MAX_DAYS} días, plantilla (`status: template` o `*-TEMPLATE.*`) que nadie usa, "
        "`status: deprecated` aún referenciado, o carpeta de capa que layers.yaml no declara."
    ),
    entity="site",
    recommendation=(
        "Pasa el borrador a active o bórralo, borra la plantilla que no se usa (o documenta para qué "
        "queda), saca las referencias a lo deprecated y declara la carpeta en layers.yaml."
    ),
)
def rule_lifecycle(ctx: RuleContext) -> list[Finding]:
    spec = RULES["LIFE-001"]
    issues = scan(ctx.root, as_of=ctx.as_of, ctx=ctx)
    known = {item.id for item in ctx.sites}
    findings: list[Finding] = []
    for issue in issues[:MAX_FINDINGS]:
        site = issue.site if issue.site in known else None
        cluster = issue.cluster if site else None
        findings.append(
            emit(
                spec,
                entity_kind="cluster" if site and cluster else "site",
                entity_id=f"{site}/{cluster}" if site and cluster else (site or issue.entity_id or "repo"),
                site=site,
                cluster=cluster,
                path=issue.path or None,
                graph_id=(f"cluster:{site}:{cluster}" if site and cluster else (f"site:{site}" if site else None)),
                message=issue.message,
            )
        )
    return findings
