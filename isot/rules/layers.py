"""Reglas de capas externas: XREF-001 (coherencia) y DRIFT-OBS-001 (declarado vs observado).

Solo se activan si el repo de datos declara capas en `layers.yaml` o guarda
capturas en `observed/`. Sin esos archivos no emiten nada: lo desconocido no se
inventa.
"""

from __future__ import annotations

from typing import Any

from isot.layers import LAYERS_FILE, canonical_from_context, cross_check, extract_all, load_layers
from isot.rules.context import RuleContext
from isot.rules.model import Finding
from isot.rules.registry import RULES, emit, rule

MAX_FINDINGS = 50
MAX_PATHS_SHOWN = 5


def layers_config(ctx: RuleContext) -> Any:
    """`layers.yaml` cargado una vez por evaluación (lo comparten varias reglas)."""
    cached = getattr(ctx, "_layers_config", None)
    if cached is None:
        cached = load_layers(ctx.root)
        setattr(ctx, "_layers_config", cached)
    return cached


_config = layers_config


def _graph_site(site: str | None) -> str | None:
    return f"site:{site}" if site else None


@rule(
    "XREF-001",
    severity="warning",
    description="Una capa declarada en layers.yaml usa una IP, CIDR, VLAN, hostname o endpoint de syslog/NTP/DNS que no coincide con el inventario canónico (o difiere entre capas).",
    entity="site",
    recommendation="Alinea la capa con el inventario (topology/index.yaml, devices, topology.services) o corrige el inventario si la capa tiene razón. layers.yaml es solo lectura: ISoT no reescribe las capas.",
)
def rule_xref(ctx: RuleContext) -> list[Finding]:
    spec = RULES["XREF-001"]
    cfg = _config(ctx)
    findings: list[Finding] = []
    for message in cfg.errors:
        findings.append(emit(spec, entity_kind="site", entity_id="layers", message=message, path=LAYERS_FILE))
    if not cfg.layers:
        return findings
    known = {site.id for site in ctx.sites}
    mismatches = cross_check(extract_all(ctx.root, cfg), canonical_from_context(ctx))
    for item in mismatches[:MAX_FINDINGS]:
        site = item.site if item.site in known else None
        findings.append(
            emit(
                spec,
                entity_kind="cluster" if item.cluster else "site",
                entity_id=f"{site}/{item.cluster}" if site and item.cluster else (site or item.layer),
                site=site,
                cluster=item.cluster if site else None,
                path=item.file,
                graph_id=f"cluster:{site}:{item.cluster}" if site and item.cluster else _graph_site(site),
                message=f"{item.file} ({item.locator}): {item.message}",
            )
        )
    if len(mismatches) > MAX_FINDINGS:
        findings.append(
            emit(
                spec,
                entity_kind="site",
                entity_id="layers",
                path=LAYERS_FILE,
                message=f"hay {len(mismatches) - MAX_FINDINGS} desfase(s) más entre capas e inventario (usa `isot xref`)",
            )
        )
    return findings


@rule(
    "DRIFT-OBS-001",
    severity="warning",
    description="Una captura de estado observado (values vivos) difiere del overlay declarado: hay ediciones hechas fuera de git.",
    entity="cluster",
    recommendation="Lleva al overlay (values_overrides del clúster) lo que quieras conservar, o descarta la captura si el cambio en vivo fue temporal.",
)
def rule_observed_drift(ctx: RuleContext) -> list[Finding]:
    spec = RULES["DRIFT-OBS-001"]
    cfg = _config(ctx)
    if not cfg.observed:
        return []
    from isot.drift import observed_entry_diff

    known = {site.id for site in ctx.sites}
    findings: list[Finding] = []
    for entry in cfg.observed:
        result = observed_entry_diff(ctx.root, entry)
        site = entry.site if entry.site in known else None
        base = {
            "entity_kind": "cluster" if site and entry.cluster else "site",
            "entity_id": f"{site}/{entry.cluster}" if site and entry.cluster else (site or entry.id),
            "site": site,
            "cluster": entry.cluster if site else None,
            "path": entry.path,
            "graph_id": f"cluster:{site}:{entry.cluster}" if site and entry.cluster else _graph_site(site),
        }
        if result["error"]:
            findings.append(emit(spec, message=f"captura {entry.id}: {result['error']}", **base))
            continue
        rows = result["differences"]
        if not rows:
            continue
        shown = ", ".join(row["path"] for row in rows[:MAX_PATHS_SHOWN])
        if len(rows) > MAX_PATHS_SHOWN:
            shown += f", … (+{len(rows) - MAX_PATHS_SHOWN})"
        counts = result["counts"]
        findings.append(
            emit(
                spec,
                message=(
                    f"captura {entry.id} ({entry.path}): {len(rows)} diferencia(s) con el overlay declarado "
                    f"[{counts['changed']} distinta(s), {counts['missing']} solo declarada(s), "
                    f"{counts['extra']} solo observada(s)]: {shown}"
                ),
                **base,
            )
        )
    return findings
