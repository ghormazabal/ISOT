"""Recursos con política de conservación (`helm.sh/resource-policy: keep`).

Un recurso marcado `keep` **no se borra** cuando el release deja de declararlo:
si se apaga en los values (`enabled: false`) o desaparece del YAML, el objeto
sigue vivo en el clúster y hay que limpiarlo a mano. Este módulo encuentra esos
casos de solo lectura, y la regla K8S-KEEP-001 los avisa.

Dos lecturas:

- **Values**: un bloque del values efectivo que lleva la anotación `keep` (o
  `resourcePolicy: keep`) y a la vez está deshabilitado.
- **Manifiestos**: un documento YAML con la anotación `keep` en una fuente
  `k8s` de `layers.yaml` o en una carpeta de salida de renders, que esté
  deshabilitado en el propio archivo (`enabled: false`, `spec.suspend: true`)
  o cuyo release coincida con un bloque deshabilitado en los values del
  clúster de esa capa.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator

import yaml

KEEP_ANNOTATION = "helm.sh/resource-policy"
KEEP = "keep"
RELEASE_LABELS = ("app.kubernetes.io/instance", "release", "app.kubernetes.io/name", "helm.sh/chart")
RELEASE_ANNOTATIONS = ("meta.helm.sh/release-name",)
DISABLED_VALUES = {"false", "disabled", "off", "no"}
YAML_SUFFIXES = (".yaml", ".yml")
MAX_FILES = 500
MAX_FILE_BYTES = 512 * 1024
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}


# --------------------------------------------------------------------------------------
# Values
# --------------------------------------------------------------------------------------


def has_keep(node: Any) -> bool:
    """¿Este nodo declara `helm.sh/resource-policy: keep` (o `resourcePolicy: keep`)?"""
    if not isinstance(node, dict):
        return False
    if _is_keep(node.get(KEEP_ANNOTATION)) or _is_keep(node.get("resourcePolicy")):
        return True
    annotations = node.get("annotations")
    if isinstance(annotations, dict) and _is_keep(annotations.get(KEEP_ANNOTATION)):
        return True
    metadata = node.get("metadata")
    if isinstance(metadata, dict):
        meta_annotations = metadata.get("annotations")
        if isinstance(meta_annotations, dict) and _is_keep(meta_annotations.get(KEEP_ANNOTATION)):
            return True
    return False


def _is_keep(value: Any) -> bool:
    return str(value or "").strip().lower() == KEEP


def is_disabled(node: Any) -> bool:
    """`enabled: false` (o `disabled`) en este nodo."""
    if not isinstance(node, dict):
        return False
    if "enabled" not in node:
        return False
    value = node.get("enabled")
    if value is False:
        return True
    return isinstance(value, str) and value.strip().lower() in DISABLED_VALUES


def disabled_keep_blocks(values: Any) -> list[str]:
    """Rutas de los bloques del values que están deshabilitados y marcados `keep`."""
    out: list[str] = []
    for path, node in _walk_dicts(values, ""):
        if path and has_keep(node) and is_disabled(node):
            out.append(path)
    return sorted(out)


def disabled_blocks(values: Any) -> dict[str, str]:
    """`{nombre del bloque deshabilitado: interruptor que lo apaga}` del values efectivo.

    Sirve para emparejar un manifiesto conservado con el interruptor que lo
    apaga (`storage.longhorn.enabled: false` ↔ release `longhorn`).
    """
    out: dict[str, str] = {}
    for path, node in _walk_dicts(values, ""):
        if not path:
            continue
        if is_disabled(node):
            out.setdefault(path.rsplit(".", 1)[-1].lower(), f"{path}.enabled: false")
        for key, value in node.items():
            # `longhorn: disabled` (sin bloque): el interruptor es el propio valor.
            if isinstance(value, str) and value.strip().lower() in DISABLED_VALUES:
                child = f"{path}.{key}" if path else str(key)
                out.setdefault(str(key).lower(), f"{child}: {value.strip()}")
    return out


def _walk_dicts(node: Any, prefix: str) -> Iterator[tuple[str, dict[str, Any]]]:
    if isinstance(node, dict):
        yield prefix, node
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            yield from _walk_dicts(value, path)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk_dicts(value, f"{prefix}[{index}]")


# --------------------------------------------------------------------------------------
# Manifiestos
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class KeepDoc:
    """Documento YAML con la anotación `keep` encontrado en una carpeta vigilada."""

    file: str
    kind: str
    name: str
    namespace: str | None = None
    release: str | None = None
    self_disabled: str | None = None  # motivo si el propio archivo lo deshabilita
    site: str | None = None
    cluster: str | None = None
    layer: str | None = None

    @property
    def label(self) -> str:
        head = f"{self.kind}/{self.name}" if self.kind else self.name
        return f"{self.namespace}/{head}" if self.namespace else head

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "kind": self.kind,
            "name": self.name,
            "namespace": self.namespace,
            "release": self.release,
            "self_disabled": self.self_disabled,
            "site": self.site,
            "cluster": self.cluster,
            "layer": self.layer,
        }


@dataclass(frozen=True)
class Folder:
    """Carpeta (o archivo) con manifiestos y el alcance al que pertenece."""

    path: str
    site: str | None = None
    cluster: str | None = None
    layer: str | None = None


def scan_manifests(root: Path, folders: Iterable[Folder]) -> list[KeepDoc]:
    """Documentos con la anotación `keep` en esas carpetas del repo de datos."""
    out: list[KeepDoc] = []
    seen: set[str] = set()
    for folder in folders:
        for path in _yaml_files(root, folder.path):
            rel = path.relative_to(root).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            for doc in _documents(path):
                if not isinstance(doc, dict) or not has_keep(doc):
                    continue
                metadata = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
                out.append(
                    KeepDoc(
                        file=rel,
                        kind=str(doc.get("kind") or "").strip(),
                        name=str(metadata.get("name") or "").strip() or "(sin nombre)",
                        namespace=str(metadata.get("namespace") or "").strip() or None,
                        release=_release_of(doc, metadata),
                        self_disabled=_self_disabled(doc),
                        site=folder.site,
                        cluster=folder.cluster,
                        layer=folder.layer,
                    )
                )
    out.sort(key=lambda item: (item.file, item.label))
    return out


def _release_of(doc: dict[str, Any], metadata: dict[str, Any]) -> str | None:
    labels = metadata.get("labels") if isinstance(metadata.get("labels"), dict) else {}
    for key in RELEASE_LABELS:
        value = str(labels.get(key) or "").strip()
        if value:
            return value.split(":")[0]
    annotations = metadata.get("annotations") if isinstance(metadata.get("annotations"), dict) else {}
    for key in RELEASE_ANNOTATIONS:
        value = str(annotations.get(key) or "").strip()
        if value:
            return value
    spec = doc.get("spec") if isinstance(doc.get("spec"), dict) else {}
    for key in ("chart", "releaseName", "release"):
        value = str(spec.get(key) or "").strip()
        if value:
            return value
    return None


def _self_disabled(doc: dict[str, Any]) -> str | None:
    if is_disabled(doc):
        return "enabled: false"
    spec = doc.get("spec") if isinstance(doc.get("spec"), dict) else {}
    if spec.get("suspend") is True:
        return "spec.suspend: true"
    if spec.get("paused") is True:
        return "spec.paused: true"
    if is_disabled(spec):
        return "spec.enabled: false"
    return None


def _yaml_files(root: Path, rel: str) -> list[Path]:
    from isot.layers import LayersError, safe_rel

    try:
        base = safe_rel(root, rel, where=f"carpeta {rel}")
    except LayersError:
        return []
    if base.is_file() and not base.is_symlink():
        return [base] if base.suffix.lower() in YAML_SUFFIXES else []
    if not base.is_dir() or base.is_symlink():
        return []
    out: list[Path] = []
    for path in sorted(base.rglob("*")):
        if len(out) >= MAX_FILES:
            break
        if any(part in SKIP_DIRS or part.startswith(".") for part in path.relative_to(base).parts):
            continue
        if path.is_file() and not path.is_symlink() and path.suffix.lower() in YAML_SUFFIXES:
            out.append(path)
    return out


def _documents(path: Path) -> list[Any]:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return []
        return list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, OSError, UnicodeDecodeError):
        return []


def orphan_reason(doc: KeepDoc, disabled: dict[str, str]) -> str | None:
    """Por qué este recurso conservado quedaría huérfano, o None si sigue activo."""
    if doc.self_disabled:
        return doc.self_disabled
    for candidate in (doc.release, doc.name):
        key = str(candidate or "").strip().lower()
        if key and key in disabled:
            return f"los values declaran {disabled[key]}"
    return None
