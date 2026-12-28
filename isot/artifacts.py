"""Insumos del clúster que caducan o se renuevan (certificados, CA, kubeconfig…).

El YAML del clúster puede declarar `artifacts:`: solo metadatos (id, tipo,
caducidad, rotación, dónde vive). El PEM, la clave o el kubeconfig **no** se
versionan (`HYG-001`). ISoT no lee el material criptográfico: muestra lo que
el inventario declara.

También junta los archivos de configuración que alimentan el clúster y cada
componente de `deployments/` (YAML del clúster, template, values, overlay,
entradas y `components[].files`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from isot.deployments import Deployment
from isot.inventory import (
    VALUES_DIRNAME,
    is_library_rel,
    load_catalog,
    load_yaml,
    rel_path,
    resolve_template_path,
)
from isot.layers import LayersError, load_layers, safe_rel

ARTIFACT_KINDS: tuple[str, ...] = ("certificate", "ca", "kubeconfig", "token", "license")
ROTATIONS: tuple[str, ...] = ("manual", "cert-manager", "rke2", "external")
DEFAULT_RENEW_DAYS = 30
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
BLOCKED_SUFFIXES = {".key", ".crt", ".csr", ".p12", ".pem"}
READABLE_SUFFIXES = {".yaml", ".yml", ".txt", ".conf", ".env", ".md", ".json", ".cfg"}
MAX_FILE_BYTES = 512 * 1024


@dataclass(frozen=True)
class Artifact:
    id: str
    kind: str
    subject: str | None = None
    issuer: str | None = None
    expires_on: str | None = None
    renew_before_days: int = DEFAULT_RENEW_DAYS
    rotation: str | None = None
    location: str | None = None
    used_by: tuple[str, ...] = ()
    description: str | None = None

    def to_dict(self, *, as_of: date | None = None) -> dict[str, Any]:
        expires = parse_date(self.expires_on)
        days_left = (expires - as_of).days if expires is not None and as_of is not None else None
        state = "unknown"
        if days_left is not None:
            if days_left < 0:
                state = "expired"
            elif days_left <= self.renew_before_days:
                state = "renew"
            else:
                state = "ok"
        return {
            "id": self.id,
            "kind": self.kind,
            "subject": self.subject,
            "issuer": self.issuer,
            "expires_on": self.expires_on,
            "renew_before_days": self.renew_before_days,
            "rotation": self.rotation,
            "location": self.location,
            "used_by": list(self.used_by),
            "description": self.description,
            "days_left": days_left,
            "state": state,
        }


def parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not DATE_RE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _names(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        text = raw.strip()
        return (text,) if text else ()
    if isinstance(raw, list):
        return tuple(str(item).strip() for item in raw if str(item or "").strip())
    return ()


def parse_artifacts(raw: Any, *, where: str = "artifacts") -> tuple[list[Artifact], list[str]]:
    """Lee `artifacts:` del YAML del clúster. Tolerante: acumula errores."""
    errors: list[str] = []
    if raw is None:
        return [], errors
    if not isinstance(raw, list):
        return [], [f"{where} debe ser una lista"]
    out: list[Artifact] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        loc = f"{where}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{loc} debe ser un mapa (id, kind)")
            continue
        artifact_id = _text(item.get("id")) or ""
        if not ID_RE.fullmatch(artifact_id):
            errors.append(f"{loc}: id={item.get('id')!r} inválido")
            continue
        if artifact_id in seen:
            errors.append(f"{loc}: id duplicado {artifact_id!r}")
            continue
        seen.add(artifact_id)
        kind = (_text(item.get("kind")) or "").lower()
        if kind not in ARTIFACT_KINDS:
            errors.append(f"{loc}: kind={item.get('kind')!r} desconocido ({', '.join(ARTIFACT_KINDS)})")
            continue
        expires_raw = item.get("expires_on")
        expires_on = None
        if expires_raw not in (None, ""):
            parsed = parse_date(expires_raw)
            if parsed is None:
                errors.append(f"{loc}: expires_on={expires_raw!r} no es YYYY-MM-DD")
            else:
                expires_on = parsed.isoformat()
        renew = item.get("renew_before_days", DEFAULT_RENEW_DAYS)
        try:
            renew_days = int(renew)
        except (TypeError, ValueError):
            errors.append(f"{loc}: renew_before_days={renew!r} debe ser un entero")
            renew_days = DEFAULT_RENEW_DAYS
        if renew_days < 0:
            errors.append(f"{loc}: renew_before_days no puede ser negativo")
            renew_days = DEFAULT_RENEW_DAYS
        rotation = (_text(item.get("rotation")) or "").lower() or None
        if rotation and rotation not in ROTATIONS:
            errors.append(f"{loc}: rotation={item.get('rotation')!r} desconocida ({', '.join(ROTATIONS)})")
            rotation = None
        out.append(
            Artifact(
                id=artifact_id,
                kind=kind,
                subject=_text(item.get("subject")),
                issuer=_text(item.get("issuer")),
                expires_on=expires_on,
                renew_before_days=renew_days,
                rotation=rotation,
                location=_text(item.get("location")),
                used_by=_names(item.get("used_by")),
                description=_text(item.get("description")),
            )
        )
    return out, errors


def blocked_secret_path(path: str) -> bool:
    name = Path(path).name.lower()
    if name.startswith("kubeconfig"):
        return True
    return Path(path).suffix.lower() in BLOCKED_SUFFIXES


def readable_config_path(path: str) -> bool:
    return Path(path).suffix.lower() in READABLE_SUFFIXES and not blocked_secret_path(path)


def _add_file(
    rows: list[dict[str, Any]],
    seen: set[tuple[str, str | None]],
    root: Path,
    path: str | None,
    role: str,
    component: str | None = None,
) -> None:
    if not path:
        return
    rel = path.strip().lstrip("./")
    if not rel or is_library_rel(rel) or blocked_secret_path(rel):
        return
    key = (rel, component)
    if key in seen:
        return
    seen.add(key)
    target = root / rel
    exists = target.is_file() and not target.is_symlink()
    rows.append(
        {
            "path": rel,
            "role": role,
            "component": component,
            "exists": exists,
            "readable": exists and readable_config_path(rel),
        }
    )


def _walk_source(root: Path, rel: str) -> list[str]:
    target = root / rel
    if target.is_file() and not target.is_symlink():
        return [rel]
    if not target.is_dir() or target.is_symlink():
        return []
    found: list[str] = []
    for child in sorted(target.rglob("*")):
        if not child.is_file() or child.is_symlink():
            continue
        child_rel = child.relative_to(root).as_posix()
        if readable_config_path(child_rel):
            found.append(child_rel)
        if len(found) >= 40:
            break
    return found


def cluster_config_files(
    root: Path,
    site_id: str,
    cluster_name: str,
    cluster: dict[str, Any],
    deployment: Deployment | None,
) -> list[dict[str, Any]]:
    """Archivos de configuración del estado deseado del clúster. No inventa rutas."""
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str | None]] = set()
    sites, _ = load_catalog(root)
    site = next((item for item in sites if item.id == site_id), None)
    if site is not None:
        _add_file(rows, seen, root, f"{site.rel_path}/clusters/{cluster_name}.yaml", "cluster")
    if deployment is not None:
        _add_file(rows, seen, root, deployment.path, "deployment")
        for item in deployment.inputs:
            _add_file(rows, seen, root, item.path, "input")
        for component in deployment.components:
            for path in component.files:
                _add_file(rows, seen, root, path, "component", component.id)
            source = component.source
            if source and ("/" in source or source.endswith((".yaml", ".yml", ".txt", ".conf"))):
                _add_file(rows, seen, root, source, "component", component.id)
    template_ref = cluster.get("template_ref")
    if template_ref:
        found = resolve_template_path(root, sites, site_id, str(template_ref))
        if found is not None:
            template_rel = rel_path(found, root)
            _add_file(rows, seen, root, template_rel, "template")
            template_dir = found.parent
            data = load_yaml(found) if found.is_file() else {}
            charts = data.get("charts") if isinstance(data, dict) else None
            if isinstance(charts, list):
                for chart in charts:
                    if not isinstance(chart, dict):
                        continue
                    values_ref = _text(chart.get("values_ref"))
                    release = _text(chart.get("name"))
                    component = None
                    if deployment is not None and release:
                        match = next((item for item in deployment.components if item.release == release), None)
                        component = match.id if match is not None else None
                    if values_ref:
                        values_path = (template_dir / values_ref).resolve()
                        try:
                            values_rel = values_path.relative_to(root.resolve()).as_posix()
                        except ValueError:
                            continue
                        _add_file(rows, seen, root, values_rel, "values", component)
                    elif release:
                        fallback = template_dir / VALUES_DIRNAME / f"{release}.yaml"
                        if fallback.is_file():
                            _add_file(
                                rows,
                                seen,
                                root,
                                fallback.relative_to(root).as_posix(),
                                "values",
                                component,
                            )
    layers = load_layers(root)
    for layer in layers.layers:
        for source in layer.sources:
            source_site = source.site or layer.site
            source_cluster = source.cluster or layer.cluster
            if source_site and source_site != site_id:
                continue
            if source_cluster and source_cluster != cluster_name:
                continue
            if not source_site and not source_cluster:
                continue
            for path in _walk_source(root, source.path):
                _add_file(rows, seen, root, path, "layer")
    rows.sort(key=lambda item: (item["role"], item["component"] or "", item["path"]))
    return rows


def read_repo_file(root: Path, path: str) -> dict[str, Any]:
    """Contenido de un archivo de configuración del repo. Rechaza secretos y rutas fuera."""
    try:
        target = safe_rel(root, path, where="path")
    except LayersError as exc:
        raise ValueError(str(exc)) from exc
    rel = target.relative_to(root.resolve()).as_posix()
    if blocked_secret_path(rel):
        raise PermissionError("ese archivo no se muestra: material criptográfico o kubeconfig")
    if not readable_config_path(rel):
        raise ValueError("solo se leen YAML, texto, conf, env, json o markdown")
    if not target.is_file() or target.is_symlink():
        raise FileNotFoundError(rel)
    if target.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("archivo demasiado grande")
    try:
        text = target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("el archivo no es texto UTF-8") from exc
    return {"path": rel, "text": text, "bytes": len(text.encode("utf-8"))}
