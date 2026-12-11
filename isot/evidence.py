"""Punteros de evidencia: `evidence/index.yaml`.

Asocia una corrida (commit del repo de datos, fecha, herramienta, resultado)
con la URL o ruta **externa** del reporte. El reporte no se versiona: HYG-001
bloquea HTML, binarios y el resto de `evidence/` salvo este índice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from isot.inventory import load_yaml

EVIDENCE_DIR = "evidence"
INDEX_NAMES = ("index.yaml", "index.yml")
RESULTS: tuple[str, ...] = ("pass", "fail", "unknown")
COMMIT_RE = re.compile(r"^(?:local|[0-9a-f]{7,64})$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
URL_RE = re.compile(r"^https?://", re.IGNORECASE)


class EvidenceError(ValueError):
    """Índice de evidencias ilegible."""


@dataclass
class Run:
    id: str
    path: str
    date: str
    tool: str
    report: str
    result: str
    commit: str | None = None
    site: str | None = None
    note: str | None = None


@dataclass
class EvidenceIssue:
    severity: str
    message: str
    path: str
    site: str | None = None


@dataclass
class EvidenceConfig:
    path: str | None = None
    runs: list[Run] = field(default_factory=list)
    issues: list[EvidenceIssue] = field(default_factory=list)


def index_path(root: Path) -> Path | None:
    folder = root / EVIDENCE_DIR
    for name in INDEX_NAMES:
        path = folder / name
        if path.is_file() and not path.is_symlink():
            return path
    return None


def _report_issue(root: Path, report: str) -> str | None:
    """None si el puntero es una URL o una ruta que no cae dentro del repo."""
    text = report.strip()
    if URL_RE.match(text):
        return None
    if text.startswith(("/", "~")):
        return None
    candidate = (root / text).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return (
        f"report {text!r} apunta dentro del repo de datos: la evidencia no se versiona "
        "(usa una URL o una ruta externa; evidence/index.yaml solo guarda el puntero)"
    )


def _parse_run(raw: Any, *, path: str, index: int) -> Run:
    where = f"runs[{index}]"
    if not isinstance(raw, dict):
        raise EvidenceError(f"{where} debe ser un mapa")
    run_id = str(raw.get("id") or "").strip()
    if not run_id:
        raise EvidenceError(f"{where} no tiene id")
    date = str(raw.get("date") or "").strip()
    if not DATE_RE.match(date):
        raise EvidenceError(f"{where}.date debe ser una fecha ISO (YYYY-MM-DD)")
    tool = str(raw.get("tool") or "").strip()
    if not tool:
        raise EvidenceError(f"{where} no tiene tool")
    report = str(raw.get("report") or "").strip()
    if not report:
        raise EvidenceError(f"{where} no tiene report (URL o ruta externa)")
    result = str(raw.get("result") or "").strip().lower()
    if result not in RESULTS:
        raise EvidenceError(f"{where}.result={raw.get('result')!r} desconocido ({' | '.join(RESULTS)})")
    commit = str(raw.get("commit") or "").strip() or None
    if commit is not None and not COMMIT_RE.fullmatch(commit):
        raise EvidenceError(f"{where}.commit debe ser un SHA (7-64 hex) o 'local'")
    site = str(raw.get("site") or "").strip() or None
    note = str(raw.get("note") or "").strip() or None
    return Run(
        id=run_id,
        path=path,
        date=date,
        tool=tool,
        report=report,
        result=result,
        commit=commit,
        site=site,
        note=note,
    )


def load_evidence(root: Path) -> EvidenceConfig:
    path = index_path(root)
    cfg = EvidenceConfig()
    if path is None:
        return cfg
    rel = path.relative_to(root).as_posix()
    cfg.path = rel
    try:
        data = load_yaml(path)
    except yaml.YAMLError as exc:
        cfg.issues.append(EvidenceIssue("error", f"{rel}: YAML inválido: {str(exc).splitlines()[0]}", rel))
        return cfg
    if data is None:
        data = {}
    if not isinstance(data, dict):
        cfg.issues.append(EvidenceIssue("error", f"{rel}: el índice debe ser un mapa", rel))
        return cfg
    runs = data.get("runs") or []
    if not isinstance(runs, list):
        cfg.issues.append(EvidenceIssue("error", f"{rel}: runs debe ser una lista", rel))
        return cfg
    for index, item in enumerate(runs):
        try:
            run = _parse_run(item, path=rel, index=index)
        except EvidenceError as exc:
            cfg.issues.append(EvidenceIssue("error", f"{rel}: {exc}", rel))
            continue
        inside = _report_issue(root, run.report)
        if inside:
            cfg.issues.append(EvidenceIssue("warning", f"{rel}: {run.id}: {inside}", rel, run.site))
        cfg.runs.append(run)
    return cfg
