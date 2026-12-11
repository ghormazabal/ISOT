"""Higiene del repo de datos: artefactos y material criptográfico versionados.

`isot init --scaffold` escribe estos patrones en el `.gitignore`. HYG-001
(error) avisa de los que igual quedaron en git (`git ls-files`). Sin
repositorio git no hay nada versionado que revisar.

`evidence/index.yaml` (y `.yml`) es la excepción: el índice de punteros sí se
versiona. El reporte en sí, no.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

# Lo que `scaffold` añade al .gitignore, además de isot.yaml / __pycache__ / .DS_Store.
SCAFFOLD_GITIGNORE_EXTRA = """\
# Cachés
.cache/
*.cache
.pytest_cache/
*.pyc

# Backups
*.bak
*.orig
backups/

# Evidencias y reportes de auditoría.
# El índice de punteros (evidence/index.yaml) sí se versiona; el reporte, no.
evidence/*
!evidence/index.yaml
!evidence/index.yml
reports/
*.html

# Material criptográfico y kubeconfigs (fuera de git)
*.key
*.crt
*.csr
*.p12
*.pem
kubeconfig*
"""

INDEX_FILES = {"evidence/index.yaml", "evidence/index.yml"}
CACHE_DIRS = {".cache", "__pycache__", ".pytest_cache"}
CRYPTO_SUFFIXES = (".key", ".crt", ".csr", ".p12", ".pem")


def blocked_reason(rel: str) -> str | None:
    """Por qué un archivo versionado no debería estarlo. None si es aceptable."""
    path = rel.replace("\\", "/").lstrip("./")
    if not path or path.startswith("../"):
        return None
    if path in INDEX_FILES:
        return None
    name = path.rsplit("/", 1)[-1]
    lower = name.lower()
    parts = path.split("/")
    if "backups" in parts:
        return "backup (backups/)"
    if path == "evidence" or path.startswith("evidence/"):
        return "evidencia versionada (evidence/; solo evidence/index.yaml es un puntero)"
    if "reports" in parts:
        return "reporte versionado (reports/)"
    if any(part in CACHE_DIRS for part in parts) or lower.endswith(".pyc") or lower.endswith(".cache"):
        return "caché"
    if lower.endswith(".bak") or lower.endswith(".orig"):
        return "backup"
    if lower.endswith(".html"):
        return "reporte html"
    for suffix in CRYPTO_SUFFIXES:
        if lower.endswith(suffix):
            return f"material criptográfico ({suffix})"
    if lower.startswith("kubeconfig"):
        return "kubeconfig"
    return None


def versioned_files(repo: Path) -> list[str]:
    """Rutas versionadas dentro de `repo` (`git ls-files`). Vacío si no hay git."""
    probe = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--is-inside-work-tree"],
        check=False,
        capture_output=True,
        timeout=30,
    )
    if probe.returncode != 0 or probe.stdout.strip() != b"true":
        return []
    listed = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "-z", "--", "."],
        check=False,
        capture_output=True,
        timeout=60,
    )
    if listed.returncode != 0:
        return []
    out = []
    for item in listed.stdout.decode("utf-8", "replace").split("\0"):
        if not item or item.startswith("../") or item.startswith(".git/") or "/.git/" in item:
            continue
        out.append(item.replace("\\", "/"))
    return out


def hygiene_hits(repo: Path) -> list[tuple[str, str]]:
    """`(ruta, motivo)` de los archivos versionados que el .gitignore de scaffold excluye."""
    return [(rel, reason) for rel in versioned_files(repo) if (reason := blocked_reason(rel))]
