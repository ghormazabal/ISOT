"""Variables de hardening por sitio, sin secretos.

Dos lugares, ambos opcionales:

- `sites/<sitio>/hardening/vars.yaml` (o `vars.yml`)
- una fuente `ansible-vars` de `layers.yaml` cuyo archivo se llama `vars.yaml`
  o `vars.yml` (la capa de baseline, si no vive junto al inventario)

La regla HARD-001 compara syslog y NTP de esos archivos con
`topology.services`. Si el sitio no declara el servicio, no se inventa un
valor canónico y no hay hallazgo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

from isot.inventory import load_yaml

HARDENING_DIR = "hardening"
VARS_NAMES = ("vars.yaml", "vars.yml")
MODES: tuple[str, ...] = ("audit", "remediate")


class HardeningError(ValueError):
    """vars de hardening ilegibles."""


@dataclass
class HardeningVars:
    site: str
    path: str
    mode: str | None
    skip_tags: list[str]
    users: list[str]
    policies: list[str]
    syslog: list[str]
    ntp: list[str]


@dataclass
class HardeningIssue:
    severity: str
    message: str
    path: str
    site: str


def _strings(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        text = raw.strip()
        return [text] if text else []
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item or "").strip()]
    if isinstance(raw, dict):
        return _strings(raw.get("servers") if "servers" in raw else raw.get("server"))
    return []


def _endpoint_host(value: str) -> str:
    text = value.strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    text = text.strip().strip("/")
    if text.count(":") == 1 and text.partition(":")[2].isdigit():
        text = text.partition(":")[0]
    return text


def parse_vars(data: Any, *, site: str, path: str) -> HardeningVars:
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise HardeningError("el archivo debe ser un mapa")
    mode_raw = data.get("mode")
    mode = None
    if mode_raw not in (None, ""):
        mode = str(mode_raw).strip().lower()
        if mode not in MODES:
            raise HardeningError(f"mode={mode_raw!r} desconocido ({' | '.join(MODES)})")
    skip = data.get("skip_tags") or []
    if isinstance(skip, str):
        skip = [part.strip() for part in skip.split(",") if part.strip()]
    elif isinstance(skip, list):
        skip = [str(item).strip() for item in skip if str(item or "").strip()]
    else:
        raise HardeningError("skip_tags debe ser una lista")
    users = []
    for item in data.get("users") or []:
        if isinstance(item, str) and item.strip():
            users.append(item.strip())
        elif isinstance(item, dict) and str(item.get("name") or "").strip():
            users.append(str(item["name"]).strip())
    policies = []
    for item in data.get("policies") or []:
        if isinstance(item, str) and item.strip():
            policies.append(item.strip())
        elif isinstance(item, dict) and str(item.get("id") or "").strip():
            policies.append(str(item["id"]).strip())
    return HardeningVars(
        site=site,
        path=path,
        mode=mode,
        skip_tags=list(skip),
        users=users,
        policies=policies,
        syslog=[_endpoint_host(item) for item in _strings(data.get("syslog"))],
        ntp=[_endpoint_host(item) for item in _strings(data.get("ntp"))],
    )


def _read(path: Path) -> Any:
    try:
        return load_yaml(path)
    except yaml.YAMLError as exc:
        raise HardeningError(f"YAML inválido: {str(exc).splitlines()[0]}") from exc


def site_vars_path(root: Path, site_rel: str) -> Path | None:
    folder = root / site_rel.strip("/") / HARDENING_DIR
    for name in VARS_NAMES:
        path = folder / name
        if path.is_file() and not path.is_symlink():
            return path
    return None


def _layer_var_files(root: Path) -> list[tuple[str, Path]]:
    """(sitio, archivo) de fuentes ansible-vars que son un vars.yaml/vars.yml."""
    from isot.layers import load_layers, safe_rel, source_files

    out: list[tuple[str, Path]] = []
    cfg = load_layers(root)
    for source in cfg.sources:
        if source.dialect != "ansible-vars" or not source.site:
            continue
        for path in source_files(root, source):
            if path.name not in VARS_NAMES:
                continue
            try:
                safe_rel(root, path.relative_to(root).as_posix(), where="hardening")
            except ValueError:
                continue
            out.append((source.site, path))
    return out


def load_hardening(root: Path, sites: Iterable[Any]) -> tuple[list[HardeningVars], list[HardeningIssue]]:
    found: list[HardeningVars] = []
    issues: list[HardeningIssue] = []
    seen: set[str] = set()

    def take(site: str, path: Path) -> None:
        rel = path.relative_to(root).as_posix()
        if rel in seen:
            return
        seen.add(rel)
        try:
            found.append(parse_vars(_read(path), site=site, path=rel))
        except HardeningError as exc:
            issues.append(HardeningIssue(severity="error", message=f"{rel}: {exc}", path=rel, site=site))

    for site in sites:
        site_id = str(getattr(site, "id", "") or "")
        rel = str(getattr(site, "rel_path", "") or f"sites/{site_id}")
        path = site_vars_path(root, rel)
        if path is not None:
            take(site_id, path)
    for site_id, path in _layer_var_files(root):
        take(site_id, path)
    return found, issues


def compare_services(doc: HardeningVars, canonical: dict[str, list[str]]) -> list[str]:
    """Mensajes de desfase. Vacío si no hay canónico para ese servicio o coincide."""
    messages = []
    for key, declared in (("syslog", doc.syslog), ("ntp", doc.ntp)):
        canon = [str(item) for item in (canonical.get(key) or []) if str(item).strip()]
        if not canon or not declared:
            continue
        canon_set = {_endpoint_host(item) for item in canon}
        declared_set = set(declared)
        if declared_set == canon_set:
            continue
        extra = sorted(declared_set - canon_set)
        missing = sorted(canon_set - declared_set)
        parts = []
        if extra:
            parts.append("de más " + ", ".join(extra))
        if missing:
            parts.append("falta " + ", ".join(missing))
        messages.append(
            f"{key} {', '.join(declared)} no coincide con topology.services.{key} "
            f"({', '.join(canon)}): {'; '.join(parts)}"
        )
    return messages
