"""Identificadores heredados al clonar un sitio (CLONE-001).

En los YAML de `sites/<sitio>/` y en las capas de `layers.yaml` que declaran
ese sitio, busca restos de otro sitio: id de sitio, nombre de grupo, repo o
prefijo de hostname. Las referencias cruzadas legítimas (`connected_to`,
`dci_peer`) no cuentan. El origen explícito se declara en
`sites/<sitio>/clone.yaml` (`cloned_from`) o en `topology.site.cloned_from`.

Sin otro sitio en el catálogo y sin `cloned_from`, la regla no inventa un
origen y no emite nada.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import yaml

from isot.inventory import load_yaml

CLONE_FILE = "clone.yaml"
SKIP_KEYS = {"connected_to", "dci_peer", "cloned_from"}
# Valores que se comparan por prefijo (grupo, repo, hostname). El resto solo
# si el valor ES el id extranjero, para no marcar prosa ni nombres de subred.
SENSITIVE_KEYS = {
    "hostname",
    "repo",
    "repository",
    "git_repo",
    "chart_repo",
    "group",
    "groups",
    "aliases",
    "prefix",
    "hostname_prefix",
}
YAML_SUFFIXES = {".yaml", ".yml"}
MAX_HITS = 30


@dataclass(frozen=True)
class CloneHit:
    site: str
    path: str
    token: str
    where: str
    message: str


def _origin_from_topology(topology: dict[str, Any] | None) -> str | None:
    if not isinstance(topology, dict):
        return None
    site = topology.get("site") if isinstance(topology.get("site"), dict) else {}
    text = str(site.get("cloned_from") or "").strip()
    return text or None


def cloned_from(root: Path, site_rel: str, topology: dict[str, Any] | None) -> str | None:
    path = root / site_rel.strip("/") / CLONE_FILE
    if path.is_file() and not path.is_symlink():
        try:
            data = load_yaml(path)
        except yaml.YAMLError:
            data = None
        if isinstance(data, dict):
            text = str(data.get("cloned_from") or "").strip()
            if text:
                return text
        elif isinstance(data, str) and data.strip():
            return data.strip()
    return _origin_from_topology(topology)


def _key_inherits(key: str, token: str) -> bool:
    low = key.lower()
    tok = token.lower()
    return low == tok or low.startswith(tok + "_") or low.startswith(tok + "-")


def _value_inherits(value: str, token: str) -> bool:
    return _key_inherits(value, token)


def _walk(node: Any, key: str, tokens: set[str], hits: list[tuple[str, str, str]]) -> None:
    if key in SKIP_KEYS:
        return
    if isinstance(node, dict):
        for child_key, value in node.items():
            name = str(child_key)
            for token in tokens:
                if _key_inherits(name, token):
                    hits.append((token, name, f"clave {name}"))
                    break
            _walk(value, name, tokens, hits)
        return
    if isinstance(node, list):
        for value in node:
            _walk(value, key, tokens, hits)
        return
    if not isinstance(node, str):
        return
    text = node.strip()
    if not text:
        return
    for token in tokens:
        if text.lower() == token.lower():
            hits.append((token, text, f"valor {text}"))
            return
        if key.lower() in SENSITIVE_KEYS and _value_inherits(text, token):
            hits.append((token, text, f"{key}={text}"))
            return


def scan_document(data: Any, tokens: set[str]) -> list[tuple[str, str, str]]:
    hits: list[tuple[str, str, str]] = []
    _walk(data, "", tokens, hits)
    return hits


def _yaml_files(folder: Path) -> list[Path]:
    if not folder.is_dir() or folder.is_symlink():
        return []
    out = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        if path.suffix.lower() not in YAML_SUFFIXES or path.name.startswith("_"):
            continue
        if path.name == CLONE_FILE:
            continue
        out.append(path)
    return out


def _layer_dirs(root: Path, site_id: str) -> list[Path]:
    from isot.layers import load_layers, safe_rel

    cfg = load_layers(root)
    out = []
    for layer in cfg.layers:
        if layer.site != site_id or not layer.path or layer.discovered:
            continue
        try:
            path = safe_rel(root, layer.path, where=layer.id)
        except ValueError:
            continue
        if path.is_dir() and not path.is_symlink():
            out.append(path)
    return out


def scan_site(
    root: Path,
    *,
    site_id: str,
    site_rel: str,
    other_ids: Iterable[str],
    origin: str | None,
) -> list[CloneHit]:
    tokens = {item.strip() for item in other_ids if item and item.strip() and item.strip() != site_id}
    if origin and origin.strip() and origin.strip() != site_id:
        tokens.add(origin.strip())
    tokens = {item for item in tokens if len(item) >= 2}
    if not tokens:
        return []
    folders = [root / site_rel.strip("/")]
    folders.extend(_layer_dirs(root, site_id))
    found: list[CloneHit] = []
    seen: set[tuple[str, str, str]] = set()
    for folder in folders:
        for path in _yaml_files(folder):
            rel = path.relative_to(root).as_posix()
            try:
                data = load_yaml(path)
            except yaml.YAMLError:
                continue
            for token, shown, where in scan_document(data, tokens):
                key = (rel, token.lower(), shown.lower())
                if key in seen:
                    continue
                seen.add(key)
                if origin and token.lower() == origin.lower():
                    label = f"del origen {origin}"
                else:
                    label = f"del sitio {token}"
                found.append(
                    CloneHit(
                        site=site_id,
                        path=rel,
                        token=token,
                        where=where,
                        message=f"{rel}: {where} conserva un identificador {label} (revisa el clon antes de dejarlo)",
                    )
                )
                if len(found) >= MAX_HITS:
                    return found
    return found


def preview_warnings(source_id: str, new_id: str, files: list[dict[str, Any]]) -> list[str]:
    """Avisos del wizard «Nuevo sitio» cuando el contenido se copia de otro sitio o plantilla."""
    if not source_id or source_id == new_id:
        return []
    from_template = source_id.startswith("plantilla:")
    origin = source_id.split(":", 1)[-1] if from_template else source_id
    messages: list[str] = []
    if not from_template:
        messages.append(
            f"Sitio copiado desde {origin}: revisa repos, grupos de inventario y prefijos de "
            "hostname heredados antes de guardar (CLONE-001)."
        )
    if not origin or origin == new_id:
        return messages
    for item in files:
        rel = str(item.get("path") or "")
        if not rel.endswith((".yaml", ".yml")) or rel.endswith(CLONE_FILE):
            continue
        text = str(item.get("content") or "")
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            continue
        for _token, _shown, where in scan_document(data, {origin}):
            messages.append(f"CLONE-001: {rel}: {where} conserva un identificador de {origin}")
            if len(messages) >= 8:
                return messages
    return messages
