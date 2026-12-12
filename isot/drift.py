"""Deriva ampliada: archivos de despliegue y estado observado.

Dos lecturas, ambas de solo lectura y dentro del mismo repo de datos:

- **Clasificación de archivos** (`classify_files`) de las carpetas de salida de
  renders y de las capas declaradas en `layers.yaml`: `managed` (lo genera ISoT
  y coincide), `drifted` (lo genera ISoT pero está modificado), `manual`
  (existe y ningún render lo genera) y `missing` (un render lo genera pero no
  está escrito). Generaliza el diff de renders a archivos que ISoT no creó.
- **Declarado vs observado** (`observed_diffs`): compara el values efectivo de
  un overlay (clúster + release, respetando `values_strategy`) con una captura
  de values vivos declarada en `layers.yaml` o guardada en `observed/`. Las
  diferencias salen por ruta de clave y las marca la regla DRIFT-OBS-001.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from isot.helm import (
    charts_from_doc,
    flatten_values,
    load_chart_values,
    merge_values,
    override_entry,
    overrides_for_release,
    resolve_strategy,
)
from isot.inventory import load_catalog, load_clusters, load_yaml, resolve_template_path
from isot.layers import LayersConfig, Observed, load_layers, safe_rel
from isot.renders import SIDECAR, RenderService

STATUSES: tuple[str, ...] = ("managed", "drifted", "manual", "missing")
MAX_FILES = 5000
MAX_FILE_BYTES = 1024 * 1024
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}


# --------------------------------------------------------------------------------------
# Clasificación de archivos de despliegue
# --------------------------------------------------------------------------------------


def classify_files(root: Path, *, layers: LayersConfig | None = None) -> dict[str, Any]:
    """`managed` / `drifted` / `manual` / `missing` por archivo de las carpetas vigiladas."""
    cfg = layers if layers is not None else load_layers(root)
    service = RenderService(root)
    rendered: dict[str, tuple[str, str]] = {}
    folders: dict[str, str | None] = {}
    errors: list[str] = list(service.config.errors)
    for instance in service.instances():
        folder, error = service.folder_for(instance)
        if not folder:
            errors.append(f"render {instance.id}: {error or 'carpeta destino inválida'}")
            continue
        # Escribir sigue prohibido si el repo vive dentro de la instalación
        # (`apply_plan`). Clasificar es de solo lectura: un ejemplo empaquetado
        # puede quedar `managed` si el archivo coincide con el render.
        if error and error != service.repo_error:
            errors.append(f"render {instance.id}: {error}")
            continue
        folders[folder] = instance.id
        result, _template = service.render(instance)
        for item in result.files:
            rendered[f"{folder}/{item['path']}"] = (instance.id, str(item.get("content") or ""))
    if service.config.target_dir:
        folders.setdefault(service.config.target_dir, None)
    for layer in cfg.layers:
        if layer.path:
            folders.setdefault(layer.path, None)

    layer_of = {layer.path: layer.id for layer in cfg.layers if layer.path}
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for folder in sorted(folders):
        for rel in _walk(root, folder):
            if rel in seen:
                continue
            seen.add(rel)
            owner = rendered.get(rel)
            if owner is None:
                status, instance_id = "manual", None
            else:
                instance_id = owner[0]
                status = "managed" if _read(root / rel) == owner[1] else "drifted"
            rows.append(
                {
                    "path": rel,
                    "status": status,
                    "instance": instance_id,
                    "layer": _layer_for(rel, layer_of),
                }
            )
    for rel, (instance_id, _content) in sorted(rendered.items()):
        if rel in seen:
            continue
        rows.append({"path": rel, "status": "missing", "instance": instance_id, "layer": _layer_for(rel, layer_of)})
    rows.sort(key=lambda item: item["path"])
    return {
        "folders": sorted(folders),
        "files": rows,
        "counts": {status: sum(1 for row in rows if row["status"] == status) for status in STATUSES},
        "errors": errors,
    }


def _layer_for(rel: str, layer_of: dict[str, str]) -> str | None:
    for path, layer_id in layer_of.items():
        if rel == path or rel.startswith(path + "/"):
            return layer_id
    return None


def _walk(root: Path, folder: str) -> list[str]:
    try:
        base = safe_rel(root, folder, where=f"carpeta {folder}")
    except ValueError:
        return []
    if not base.is_dir() or base.is_symlink():
        return []
    out: list[str] = []
    for path in sorted(base.rglob("*")):
        if len(out) >= MAX_FILES:
            break
        parts = path.relative_to(base).parts
        if any(part in SKIP_DIRS for part in parts) or path.name == SIDECAR:
            continue
        if path.is_file() and not path.is_symlink():
            out.append(path.relative_to(root).as_posix())
    return out


def _read(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


# --------------------------------------------------------------------------------------
# Declarado vs observado
# --------------------------------------------------------------------------------------


def declared_values(root: Path, site: str, cluster_name: str, release: str | None) -> tuple[Any, str | None]:
    """Values efectivos del overlay declarado (template + override con su estrategia)."""
    sites, _spaces = load_catalog(root)
    clusters = [
        item
        for item in load_clusters(root, sites)
        if str(item.get("_site") or "") == site
        and str(item.get("cluster_name") or item.get("_stem") or "") == cluster_name
    ]
    if not clusters:
        return None, f"no existe el clúster {site}/{cluster_name}"
    cluster = clusters[0]
    template_ref = str(cluster.get("template_ref") or "").strip()
    if not template_ref:
        return None, f"{site}/{cluster_name} no declara template_ref"
    path = resolve_template_path(root, sites, site, template_ref)
    if path is None:
        return None, f"template_ref={template_ref!r} de {site}/{cluster_name} no se resuelve"
    try:
        doc = load_yaml(path)
    except yaml.YAMLError as exc:
        return None, f"template {template_ref} inválido: {str(exc).splitlines()[0]}"
    charts = charts_from_doc(doc if isinstance(doc, dict) else {})
    if release:
        charts = [chart for chart in charts if chart["name"] == release]
        if not charts:
            return None, f"el template {template_ref} no declara el release {release}"
    merged: Any = {}
    for chart in charts:
        values, _source, _rel, error = load_chart_values(path, chart)
        base = values if (not error and isinstance(values, dict)) else {}
        override = overrides_for_release(cluster, chart["name"])
        strategy, replace_keys = resolve_strategy(chart, override_entry(cluster, chart["name"]))
        effective = merge_values(base, override, strategy=strategy, replace_keys=replace_keys) if override else base
        merged = merge_values(merged, effective) if merged else effective
    return merged, None


def diff_values(declared: Any, observed: Any) -> list[dict[str, Any]]:
    """Diferencias por ruta de clave: `changed`, `missing` (solo declarado) y `extra` (solo observado)."""
    left = dict(flatten_values(declared if isinstance(declared, dict) else {}))
    right = dict(flatten_values(observed if isinstance(observed, dict) else {}))
    rows: list[dict[str, Any]] = []
    for key in sorted(set(left) | set(right)):
        if key in left and key in right:
            if left[key] != right[key]:
                rows.append({"path": key, "status": "changed", "declared": left[key], "observed": right[key]})
        elif key in left:
            rows.append({"path": key, "status": "missing", "declared": left[key], "observed": None})
        else:
            rows.append({"path": key, "status": "extra", "declared": None, "observed": right[key]})
    return rows


def observed_entry_diff(root: Path, entry: Observed) -> dict[str, Any]:
    """Una captura observada contra su overlay declarado."""
    out: dict[str, Any] = {**entry.to_dict(), "error": None, "differences": [], "counts": {}}
    if not entry.site or not entry.cluster:
        out["error"] = f"{entry.path}: la captura no indica site/cluster (declárala en layers.yaml)"
        return out
    try:
        path = safe_rel(root, entry.path, where=f"observed[{entry.id}]")
    except ValueError as exc:
        out["error"] = str(exc)
        return out
    if not path.is_file() or path.is_symlink():
        out["error"] = f"no existe {entry.path}"
        return out
    try:
        observed = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
        out["error"] = f"{entry.path}: no se pudo leer ({str(exc).splitlines()[0]})"
        return out
    declared, error = declared_values(root, entry.site, entry.cluster, entry.release)
    if error:
        out["error"] = error
        return out
    rows = diff_values(declared, observed)
    out["differences"] = rows
    out["counts"] = {key: sum(1 for row in rows if row["status"] == key) for key in ("changed", "missing", "extra")}
    return out


def observed_diffs(root: Path, *, layers: LayersConfig | None = None) -> list[dict[str, Any]]:
    cfg = layers if layers is not None else load_layers(root)
    return [observed_entry_diff(root, entry) for entry in cfg.observed]


def drift_report(root: Path) -> dict[str, Any]:
    """Payload único para la CLI y la API: clasificación de archivos + observado."""
    cfg = load_layers(root)
    files = classify_files(root, layers=cfg)
    observed = observed_diffs(root, layers=cfg)
    return {
        "files": files["files"],
        "folders": files["folders"],
        "counts": files["counts"],
        "errors": files["errors"] + list(cfg.errors),
        "observed": observed,
        "observed_counts": {
            "captures": len(observed),
            "with_differences": sum(1 for item in observed if item["differences"]),
            "errors": sum(1 for item in observed if item["error"]),
        },
    }


# --------------------------------------------------------------------------------------
# CLI: isot drift
# --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """Clasifica los archivos de despliegue y compara declarado vs observado."""
    import argparse
    import json
    import sys

    from isot.config import add_repo_arguments, cli_resolve

    parser = argparse.ArgumentParser(
        prog="isot drift",
        description="Archivos gestionados/manuales/desfasados y capturas de estado observado.",
    )
    add_repo_arguments(parser)
    parser.add_argument(
        "--status",
        action="append",
        choices=STATUSES,
        default=None,
        help="Filtra la lista de archivos por estado (repetible).",
    )
    parser.add_argument("--format", dest="fmt", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if getattr(args, "all_repos", False):
        print("error: isot drift trabaja sobre un repositorio (usa --repo o --repo-id)", file=sys.stderr)
        return 2
    resolved = cli_resolve(args.root, args.config, repo_id=args.repo_id)
    if resolved is None:
        return 2
    report = drift_report(resolved.repo)
    wanted = set(args.status or STATUSES)
    if args.fmt == "json":
        print(json.dumps({**report, "files": [row for row in report["files"] if row["status"] in wanted]}, ensure_ascii=False, indent=2))
    else:
        for message in report["errors"]:
            print(f"[ERROR] {message}")
        counts = report["counts"]
        print(
            f"archivos: {counts['managed']} gestionado(s), {counts['drifted']} desfasado(s), "
            f"{counts['manual']} manual(es), {counts['missing']} sin escribir"
        )
        for row in report["files"]:
            if row["status"] not in wanted:
                continue
            extra = f" (render {row['instance']})" if row["instance"] else (f" (capa {row['layer']})" if row["layer"] else "")
            print(f"  [{row['status']}] {row['path']}{extra}")
        observed = report["observed_counts"]
        print(f"capturas observadas: {observed['captures']} ({observed['with_differences']} con diferencias)")
        for item in report["observed"]:
            if item["error"]:
                print(f"  [ERROR] {item['id']}: {item['error']}")
                continue
            for row in item["differences"]:
                print(f"  [{row['status']}] {item['id']} {row['path']}: declarado={row['declared']!r} observado={row['observed']!r}")
    has_drift = bool(report["counts"]["drifted"]) or report["observed_counts"]["with_differences"] > 0
    return 1 if has_drift or report["errors"] or report["observed_counts"]["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
