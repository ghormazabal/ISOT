"""HYG-001: archivos de backup, evidencia, caché o material criptográfico versionados."""

from __future__ import annotations

from isot.hygiene import hygiene_hits
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule

MAX_FINDINGS = 40


@rule(
    "HYG-001",
    severity="error",
    description="El repo de datos versiona backups, evidencias, reportes, cachés, certificados, claves o un kubeconfig (git ls-files).",
    entity="site",
    recommendation="Quítalo del índice de git y déjalo en el .gitignore (isot init --scaffold ya trae los patrones). La evidencia se versiona solo como puntero en evidence/index.yaml.",
)
def rule_hygiene(ctx: RuleContext) -> list[Finding]:
    spec = RULES["HYG-001"]
    hits = hygiene_hits(ctx.root)
    findings: list[Finding] = []
    for rel, reason in hits[:MAX_FINDINGS]:
        findings.append(
            emit(
                spec,
                entity_kind="site",
                entity_id="hygiene",
                path=rel,
                message=f"{rel}: {reason} está versionado",
            )
        )
    if len(hits) > MAX_FINDINGS:
        findings.append(
            emit(
                spec,
                entity_kind="site",
                entity_id="hygiene",
                message=f"hay {len(hits) - MAX_FINDINGS} archivo(s) más que no deberían estar versionados",
            )
        )
    return findings
