"""Capas y fuentes externas de un repositorio de datos (`layers.yaml`).

Un repo de datos puede guardar, además del inventario canónico, las **capas**
de despliegue que lo consumen: manifiestos Kubernetes, values de Helm, vars de
Ansible, archivos `clave=valor` y modelos propios. `layers.yaml` (opcional, en
la raíz) declara dónde están y en qué dialecto, para poder cruzar sus valores
compartidos (IPs, CIDRs, VLANs, hostnames y endpoints de syslog/NTP/DNS) con el
inventario: regla XREF-001.

Todo es tolerante y de solo lectura: un archivo ilegible o un dialecto que no
encaja se salta sin romper nada, y ISoT nunca escribe en las capas. Lo
desconocido no se rellena: si el inventario no declara un dato canónico (p.ej.
`topology.services.syslog`), no se compara contra nada.

`observed:` asocia una captura de estado **observado** (values vivos exportados
a YAML) a un overlay declarado (clúster + release), para detectar ediciones de
urgencia hechas fuera de git: regla DRIFT-OBS-001.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

import yaml

from isot.inventory import load_catalog, load_clusters, load_devices, load_topology

LAYERS_FILE = "layers.yaml"
OBSERVED_DIR = "observed"
DIALECTS: tuple[str, ...] = ("k8s", "helm-values", "ansible-vars", "env", "model")
YAML_DIALECTS = {"k8s", "helm-values", "ansible-vars", "model"}
YAML_SUFFIXES = (".yaml", ".yml")
ENV_SUFFIXES = (".env", ".conf", ".cfg", ".ini", ".properties")
KINDS: tuple[str, ...] = ("ip", "cidr", "vlan", "hostname", "syslog", "ntp", "dns")
ENDPOINT_KINDS: tuple[str, ...] = ("syslog", "ntp", "dns")
SERVICE_KEYS: tuple[str, ...] = ENDPOINT_KINDS

MAX_FILES_PER_SOURCE = 200
MAX_FILE_BYTES = 512 * 1024
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")
IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
HOSTNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{1,62}(?:\.[A-Za-z0-9-]{1,63})*$")
ENV_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*[=:]\s*(.*)$")

SYSLOG_HINTS = ("syslog", "rsyslog", "log_server", "logserver", "log_host", "loghost")
NTP_HINTS = ("ntp", "chrony", "timeserver", "time_server")
DNS_HINTS = ("dns", "nameserver", "name_server", "resolver", "resolvers")
IP_HINTS = ("ip", "address", "addr", "vip", "gateway", "host", "endpoint", "server", "peer", "cidr", "subnet")
HOST_HINTS = ("host", "hostname", "node", "server", "member", "fqdn", "target")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "rendered"}


class LayersError(ValueError):
    """layers.yaml inválido (mensaje para el usuario)."""


# --------------------------------------------------------------------------------------
# Modelo
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LayerSource:
    id: str
    dialect: str
    path: str  # relativa a la raíz del repo de datos (archivo o carpeta)
    layer: str
    site: str | None = None
    cluster: str | None = None
    description: str | None = None


@dataclass
class Layer:
    id: str
    path: str
    description: str | None = None
    site: str | None = None
    cluster: str | None = None
    status: str | None = None
    discovered: bool = False
    sources: list[LayerSource] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "description": self.description,
            "site": self.site,
            "cluster": self.cluster,
            "status": self.status,
            "discovered": self.discovered,
            "sources": [
                {"id": s.id, "dialect": s.dialect, "path": s.path, "site": s.site, "cluster": s.cluster}
                for s in self.sources
            ],
        }


@dataclass(frozen=True)
class Observed:
    """Captura de values vivos asociada a un overlay declarado."""

    id: str
    path: str
    site: str | None = None
    cluster: str | None = None
    release: str | None = None
    description: str | None = None
    discovered: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "site": self.site,
            "cluster": self.cluster,
            "release": self.release,
            "description": self.description,
            "discovered": self.discovered,
        }


@dataclass
class LayersConfig:
    path: str = LAYERS_FILE
    exists: bool = False
    layers: list[Layer] = field(default_factory=list)
    observed: list[Observed] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def sources(self) -> list[LayerSource]:
        return [source for layer in self.layers for source in layer.sources]

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "exists": self.exists,
            "layers": [layer.to_dict() for layer in self.layers],
            "observed": [item.to_dict() for item in self.observed],
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class Observation:
    """Un valor compartido encontrado en una capa."""

    kind: str
    value: str
    file: str
    locator: str
    layer: str
    source: str
    site: str | None = None
    cluster: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "value": self.value,
            "file": self.file,
            "locator": self.locator,
            "layer": self.layer,
            "source": self.source,
            "site": self.site,
            "cluster": self.cluster,
        }


# --------------------------------------------------------------------------------------
# Carga de layers.yaml
# --------------------------------------------------------------------------------------


def safe_rel(root: Path, rel: str, *, where: str) -> Path:
    """Ruta dentro del repo de datos: sin `..`, absolutas, `.git` ni symlinks que escapen."""
    text = str(rel or "").strip().strip("/")
    if not text:
        raise LayersError(f"{where}: ruta vacía")
    candidate = Path(text)
    if candidate.is_absolute() or any(part in {"..", ".git"} for part in candidate.parts):
        raise LayersError(f"{where}: ruta inválida {text!r} (relativa, sin .. ni .git)")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise LayersError(f"{where}: {text!r} sale del repositorio de datos")
    return resolved


def load_layers(root: Path) -> LayersConfig:
    """`layers.yaml` + capturas descubiertas en `observed/`. Nunca lanza: acumula errores."""
    cfg = LayersConfig()
    path = root / LAYERS_FILE
    data: Any = None
    if path.is_file() and not path.is_symlink():
        cfg.exists = True
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
            cfg.errors.append(f"{LAYERS_FILE}: no se pudo leer ({str(exc).splitlines()[0]})")
            data = None
    if data is not None:
        if not isinstance(data, dict):
            cfg.errors.append(f"{LAYERS_FILE}: debe ser un mapa YAML con layers: [...]")
        else:
            version = data.get("version", 1)
            if version != 1:
                cfg.errors.append(f"{LAYERS_FILE}: version={version!r} no soportada (usa version: 1)")
            _parse_layers(root, data.get("layers"), cfg)
            _parse_observed(root, data.get("observed"), cfg)
    cfg.observed.extend(_discover_observed(root, {item.path for item in cfg.observed}))
    cfg.observed.sort(key=lambda item: item.id)
    discovered = _discover_deployments(root, {source.path for source in cfg.sources})
    if discovered is not None:
        cfg.layers.append(discovered)
    return cfg


def _layer_status(value: Any, where: str, cfg: LayersConfig) -> str | None:
    from isot.lifecycle import STATUSES, parse_status

    if value is None or str(value).strip() == "":
        return None
    status = parse_status(value)
    if status is None:
        cfg.errors.append(f"{where}={value!r} desconocido ({' | '.join(STATUSES)})")
    return status


def _discover_deployments(root: Path, covered: set[str]) -> Layer | None:
    """`deployments/*.yaml` entra como capa `model`: sus hostnames y grupos los cruza XREF-001."""
    from isot.deployments import DEPLOYMENTS_DIR, load_deployments

    sources: list[LayerSource] = []
    for deployment in load_deployments(root).deployments:
        if deployment.path in covered or any(
            deployment.path.startswith(item.rstrip("/") + "/") for item in covered
        ):
            continue
        sources.append(
            LayerSource(
                id=deployment.id,
                dialect="model",
                path=deployment.path,
                layer=DEPLOYMENTS_DIR,
                site=deployment.site,
                cluster=deployment.cluster,
                description=deployment.description,
            )
        )
    if not sources:
        return None
    return Layer(
        id=DEPLOYMENTS_DIR,
        path=DEPLOYMENTS_DIR,
        description="Modelo de despliegue (descubierto)",
        discovered=True,
        sources=sources,
    )


def _parse_layers(root: Path, raw: Any, cfg: LayersConfig) -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        cfg.errors.append(f"{LAYERS_FILE}: layers debe ser una lista")
        return
    seen: set[str] = set()
    for index, item in enumerate(raw):
        where = f"{LAYERS_FILE}: layers[{index}]"
        if not isinstance(item, dict):
            cfg.errors.append(f"{where} debe ser un mapa (id, path, sources)")
            continue
        layer_id = str(item.get("id") or "").strip()
        if not ID_RE.fullmatch(layer_id):
            cfg.errors.append(f"{where}: id={item.get('id')!r} inválido (minúsculas, números, . _ -)")
            continue
        if layer_id in seen:
            cfg.errors.append(f"{where}: id duplicado {layer_id!r}")
            continue
        seen.add(layer_id)
        rel = str(item.get("path") or "").strip().strip("/")
        try:
            safe_rel(root, rel or ".", where=f"{where}.path")
        except LayersError as exc:
            cfg.errors.append(str(exc))
            continue
        layer = Layer(
            id=layer_id,
            path=rel,
            description=_text(item.get("description")),
            site=_text(item.get("site")),
            cluster=_text(item.get("cluster")),
            status=_layer_status(item.get("status"), f"{where}.status", cfg),
        )
        _parse_sources(root, item.get("sources"), layer, cfg)
        cfg.layers.append(layer)


def _parse_sources(root: Path, raw: Any, layer: Layer, cfg: LayersConfig) -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        cfg.errors.append(f"{LAYERS_FILE}: layers[{layer.id}].sources debe ser una lista")
        return
    seen: set[str] = set()
    for index, item in enumerate(raw):
        where = f"{LAYERS_FILE}: layers[{layer.id}].sources[{index}]"
        if not isinstance(item, dict):
            cfg.errors.append(f"{where} debe ser un mapa (id, dialect, path)")
            continue
        source_id = str(item.get("id") or "").strip()
        if not ID_RE.fullmatch(source_id):
            cfg.errors.append(f"{where}: id={item.get('id')!r} inválido")
            continue
        if source_id in seen:
            cfg.errors.append(f"{where}: id duplicado {source_id!r}")
            continue
        seen.add(source_id)
        dialect = str(item.get("dialect") or "").strip().lower()
        if dialect not in DIALECTS:
            cfg.errors.append(f"{where}: dialect={item.get('dialect')!r} desconocido ({', '.join(DIALECTS)})")
            continue
        rel = str(item.get("path") or "").strip().strip("/")
        full = f"{layer.path}/{rel}".strip("/") if layer.path else rel
        try:
            safe_rel(root, full, where=f"{where}.path")
        except LayersError as exc:
            cfg.errors.append(str(exc))
            continue
        layer.sources.append(
            LayerSource(
                id=source_id,
                dialect=dialect,
                path=full,
                layer=layer.id,
                site=_text(item.get("site")) or layer.site,
                cluster=_text(item.get("cluster")) or layer.cluster,
                description=_text(item.get("description")),
            )
        )


def _parse_observed(root: Path, raw: Any, cfg: LayersConfig) -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        cfg.errors.append(f"{LAYERS_FILE}: observed debe ser una lista")
        return
    seen: set[str] = set()
    for index, item in enumerate(raw):
        where = f"{LAYERS_FILE}: observed[{index}]"
        if not isinstance(item, dict):
            cfg.errors.append(f"{where} debe ser un mapa (id, path, cluster, release)")
            continue
        obs_id = str(item.get("id") or "").strip()
        if not ID_RE.fullmatch(obs_id):
            cfg.errors.append(f"{where}: id={item.get('id')!r} inválido")
            continue
        if obs_id in seen:
            cfg.errors.append(f"{where}: id duplicado {obs_id!r}")
            continue
        seen.add(obs_id)
        rel = str(item.get("path") or "").strip().strip("/")
        try:
            safe_rel(root, rel, where=f"{where}.path")
        except LayersError as exc:
            cfg.errors.append(str(exc))
            continue
        cfg.observed.append(
            Observed(
                id=obs_id,
                path=rel,
                site=_text(item.get("site")),
                cluster=_text(item.get("cluster")),
                release=_text(item.get("release")),
                description=_text(item.get("description")),
            )
        )


def _discover_observed(root: Path, known: set[str]) -> list[Observed]:
    """Convención `observed/<sitio>/<clúster>/<release>.yaml` sin declararla en layers.yaml."""
    base = root / OBSERVED_DIR
    if not base.is_dir() or base.is_symlink():
        return []
    out: list[Observed] = []
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.suffix.lower() not in YAML_SUFFIXES:
            continue
        rel = path.relative_to(root).as_posix()
        if rel in known:
            continue
        parts = path.relative_to(base).parts
        if len(parts) != 3:
            continue
        site, cluster, filename = parts
        release = Path(filename).stem
        out.append(
            Observed(
                id=f"{site}-{cluster}-{release}".lower(),
                path=rel,
                site=site,
                cluster=cluster,
                release=release,
                discovered=True,
            )
        )
    return out


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


# --------------------------------------------------------------------------------------
# Parsers tolerantes por dialecto
# --------------------------------------------------------------------------------------


def source_files(root: Path, source: LayerSource) -> list[Path]:
    """Archivos legibles de una fuente (un archivo o una carpeta, recursiva)."""
    try:
        base = safe_rel(root, source.path, where=f"layers[{source.layer}].sources[{source.id}]")
    except LayersError:
        return []
    suffixes = YAML_SUFFIXES if source.dialect in YAML_DIALECTS else ENV_SUFFIXES
    if base.is_file() and not base.is_symlink():
        return [base]
    if not base.is_dir() or base.is_symlink():
        return []
    out: list[Path] = []
    for path in sorted(base.rglob("*")):
        if len(out) >= MAX_FILES_PER_SOURCE:
            break
        if any(part in SKIP_DIRS or part.startswith(".") for part in path.relative_to(base).parts):
            continue
        if path.is_file() and not path.is_symlink() and path.suffix.lower() in suffixes:
            out.append(path)
    return out


def _read(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def extract_source(root: Path, source: LayerSource) -> list[Observation]:
    """Valores compartidos de una fuente. Un archivo ilegible se salta en silencio."""
    out: list[Observation] = []
    for path in source_files(root, source):
        text = _read(path)
        if text is None:
            continue
        rel = path.relative_to(root).as_posix()
        pairs = _env_pairs(text) if source.dialect == "env" else _yaml_pairs(text)
        for locator, key, value in pairs:
            for kind, found in classify(key, value):
                out.append(
                    Observation(
                        kind=kind,
                        value=found,
                        file=rel,
                        locator=locator,
                        layer=source.layer,
                        source=source.id,
                        site=source.site,
                        cluster=source.cluster,
                    )
                )
    return out


def extract_all(root: Path, cfg: LayersConfig | None = None) -> list[Observation]:
    cfg = cfg or load_layers(root)
    out: list[Observation] = []
    for source in cfg.sources:
        out.extend(extract_source(root, source))
    return out


def _yaml_pairs(text: str) -> list[tuple[str, str, Any]]:
    """(locator, clave, valor escalar) de un YAML, posiblemente multi-documento."""
    try:
        documents = list(yaml.safe_load_all(text))
    except yaml.YAMLError:
        return []
    rows: list[tuple[str, str, Any]] = []
    for index, document in enumerate(documents):
        prefix = "" if len(documents) == 1 else f"[{index}]"
        rows.extend(_walk(document, prefix))
    return rows


def _walk(node: Any, prefix: str) -> Iterator[tuple[str, str, Any]]:
    if isinstance(node, dict):
        for key, value in node.items():
            name = str(key)
            path = f"{prefix}.{name}" if prefix else name
            if isinstance(value, (dict, list)):
                if _is_hosts_map(name, value):
                    for host in value:
                        yield f"{path}.{host}", "hostname", str(host)
                yield from _walk(value, path)
            else:
                yield path, name, value
    elif isinstance(node, list):
        for index, value in enumerate(node):
            path = f"{prefix}[{index}]"
            if isinstance(value, (dict, list)):
                yield from _walk(value, path)
            else:
                # Hereda el nombre de la clave que contiene la lista (dns_servers: [...]).
                yield path, prefix.rsplit(".", 1)[-1].split("[", 1)[0], value


def _is_hosts_map(key: str, value: Any) -> bool:
    """Inventario Ansible: `hosts:` cuyas claves son hostnames."""
    if key.lower() not in {"hosts", "children_hosts"} or not isinstance(value, dict):
        return False
    return all(HOSTNAME_RE.fullmatch(str(name)) or IPV4_RE.fullmatch(str(name)) for name in value)


def _env_pairs(text: str) -> list[tuple[str, str, Any]]:
    """`clave=valor` de un .env/.conf; locator = número de línea."""
    rows: list[tuple[str, str, Any]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";", "[")):
            continue
        match = ENV_LINE_RE.match(line)
        if not match:
            continue
        key, raw = match.group(1), match.group(2).strip()
        raw = raw.split(" #", 1)[0].strip().strip("\"'")
        if not raw:
            continue
        for part in _split_list(raw):
            rows.append((f"línea {number}", key, part))
    return rows


def _split_list(value: str) -> list[str]:
    parts = [item.strip() for item in re.split(r"[,\s]+", value) if item.strip()]
    return parts or [value]


def classify(key: str, value: Any) -> list[tuple[str, str]]:
    """(kind, valor normalizado) de un par clave/valor. Lista vacía = no interesa."""
    if isinstance(value, bool) or value is None:
        return []
    name = str(key).lower()
    if isinstance(value, int):
        return [("vlan", str(value))] if "vlan" in name and 1 <= value <= 4094 else []
    text = str(value).strip()
    if not text or text.startswith(("${", "{{", "<")):
        return []
    endpoint = _endpoint_kind(name)
    if endpoint:
        host = _endpoint_host(text)
        return [(endpoint, host)] if host else []
    if "vlan" in name:
        try:
            number = int(text)
        except ValueError:
            return []
        return [("vlan", str(number))] if 1 <= number <= 4094 else []
    if "/" in text:
        try:
            network = ipaddress.ip_network(text, strict=False)
        except ValueError:
            return []
        return [("cidr", str(network))]
    try:
        ipaddress.ip_address(text)
    except ValueError:
        pass
    else:
        return [("ip", text)] if any(hint in name for hint in IP_HINTS) else []
    if any(hint in name for hint in HOST_HINTS) and HOSTNAME_RE.fullmatch(text):
        return [("hostname", text)]
    return []


def _endpoint_kind(name: str) -> str | None:
    if any(hint in name for hint in SYSLOG_HINTS):
        return "syslog"
    if any(hint in name for hint in NTP_HINTS):
        return "ntp"
    if any(hint in name for hint in DNS_HINTS):
        return "dns"
    return None


def _endpoint_host(text: str) -> str | None:
    """`10.0.0.1`, `10.0.0.1:514`, `udp://host:514` → host."""
    candidate = text.split("://", 1)[-1].strip().strip("/")
    if not candidate:
        return None
    if candidate.count(":") == 1:
        head, _, tail = candidate.partition(":")
        if tail.isdigit():
            candidate = head
    candidate = candidate.strip()
    if IPV4_RE.fullmatch(candidate) or HOSTNAME_RE.fullmatch(candidate):
        return candidate
    try:
        ipaddress.ip_address(candidate)
    except ValueError:
        return None
    return candidate


# --------------------------------------------------------------------------------------
# Inventario canónico
# --------------------------------------------------------------------------------------


@dataclass
class SiteCanonical:
    id: str
    subnets: list[tuple[str, Any]] = field(default_factory=list)
    cluster_cidrs: list[tuple[str, Any]] = field(default_factory=list)
    vlans: set[int] = field(default_factory=set)
    hostnames: set[str] = field(default_factory=set)
    services: dict[str, list[str]] = field(default_factory=dict)

    def subnet_for(self, address: str) -> str | None:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return None
        for name, network in self.subnets + self.cluster_cidrs:
            if ip in network:
                return name
        return None

    def knows_cidr(self, cidr: str) -> bool:
        try:
            network = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            return False
        return any(network.subnet_of(known) for _name, known in self.subnets + self.cluster_cidrs if known.version == network.version)


@dataclass
class Canonical:
    sites: dict[str, SiteCanonical] = field(default_factory=dict)

    def scope(self, site: str | None) -> list[SiteCanonical]:
        if site and site in self.sites:
            return [self.sites[site]]
        return list(self.sites.values())

    def services(self, kind: str, site: str | None = None) -> list[str]:
        out: list[str] = []
        for entry in self.scope(site):
            for value in entry.services.get(kind) or []:
                if value not in out:
                    out.append(value)
        return out


def _network(value: Any) -> Any | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return ipaddress.ip_network(text, strict=False)
    except ValueError:
        return None


def canonical_from_parts(
    sites: Iterable[Any],
    devices: Iterable[Any],
    clusters: Iterable[dict[str, Any]],
    topologies: dict[str, dict[str, Any]],
) -> Canonical:
    out = Canonical()
    for site in sites:
        topology = topologies.get(site.id) or {}
        entry = SiteCanonical(id=site.id)
        for item in topology.get("subnets") or []:
            if not isinstance(item, dict):
                continue
            network = _network(item.get("cidr"))
            if network is not None:
                entry.subnets.append((str(item.get("name") or item.get("cidr")), network))
        for item in topology.get("vlans") or []:
            if not isinstance(item, dict):
                continue
            try:
                entry.vlans.add(int(item.get("id")))
            except (TypeError, ValueError):
                continue
        site_block = topology.get("site") if isinstance(topology.get("site"), dict) else {}
        services = topology.get("services") if isinstance(topology.get("services"), dict) else {}
        for key in SERVICE_KEYS:
            values = services.get(key)
            if values is None and key == "dns":
                values = site_block.get("dns_servers")
            if values is None and key == "ntp":
                values = site_block.get("ntp_servers")
            entry.services[key] = _endpoint_list(values)
        out.sites[site.id] = entry
    for device in devices:
        site_entry = out.sites.get(device.site_id)
        if site_entry is not None:
            site_entry.hostnames.add(device.hostname.lower())
    for cluster in clusters:
        site_entry = out.sites.get(str(cluster.get("_site") or ""))
        if site_entry is None:
            continue
        name = str(cluster.get("cluster_name") or cluster.get("_stem") or "")
        if name:
            site_entry.hostnames.add(name.lower())
        for key in ("pod_cidr", "service_cidr"):
            network = _network(cluster.get(key))
            if network is not None:
                site_entry.cluster_cidrs.append((f"{name}.{key}", network))
        for node in cluster.get("nodes") or []:
            if isinstance(node, dict):
                host = str(node.get("hostname") or node.get("name") or "").strip()
                if host:
                    site_entry.hostnames.add(host.lower())
    return out


def _endpoint_list(values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, (str, int)):
        values = [values]
    if not isinstance(values, list):
        return []
    out: list[str] = []
    for item in values:
        host = _endpoint_host(str(item))
        if host and host not in out:
            out.append(host)
    return out


def canonical_from_root(root: Path) -> Canonical:
    sites, _spaces = load_catalog(root)
    devices = load_devices(root, sites)
    clusters = load_clusters(root, sites)
    topologies = {site.id: load_topology(site) for site in sites}
    return canonical_from_parts(sites, devices, clusters, topologies)


def canonical_from_context(ctx: Any) -> Canonical:
    return canonical_from_parts(ctx.sites, ctx.devices, ctx.clusters, ctx.topologies)


# --------------------------------------------------------------------------------------
# Cruce capas ↔ inventario (XREF-001) y entre repositorios
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Mismatch:
    """Un desfase entre una capa y el inventario canónico (o entre capas)."""

    kind: str  # ip | cidr | vlan | hostname | syslog | ntp | dns | conflict
    message: str
    file: str
    locator: str
    layer: str
    site: str | None = None
    cluster: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "message": self.message,
            "file": self.file,
            "locator": self.locator,
            "layer": self.layer,
            "site": self.site,
            "cluster": self.cluster,
        }


def _site_label(observation: Observation, canonical: Canonical) -> str:
    if observation.site:
        return observation.site
    return "el inventario" if len(canonical.sites) != 1 else next(iter(canonical.sites))


def cross_check(observations: Iterable[Observation], canonical: Canonical) -> list[Mismatch]:
    """Desfases de las capas contra el inventario, más el mismo dato con valores distintos."""
    out: list[Mismatch] = []
    endpoints: dict[tuple[str, str | None], dict[str, list[Observation]]] = {}
    for item in observations:
        scope = canonical.scope(item.site)
        if not scope:
            continue
        label = _site_label(item, canonical)
        if item.kind == "ip":
            if any(entry.subnets or entry.cluster_cidrs for entry in scope) and not any(
                entry.subnet_for(item.value) for entry in scope
            ):
                out.append(_mismatch(item, f"IP {item.value} no cae en ninguna subred conocida de {label}"))
        elif item.kind == "cidr":
            if any(entry.subnets or entry.cluster_cidrs for entry in scope) and not any(
                entry.knows_cidr(item.value) for entry in scope
            ):
                out.append(_mismatch(item, f"CIDR {item.value} no está en las subredes de {label}"))
        elif item.kind == "vlan":
            if any(entry.vlans for entry in scope) and not any(int(item.value) in entry.vlans for entry in scope):
                out.append(_mismatch(item, f"VLAN {item.value} no está en la topología de {label}"))
        elif item.kind == "hostname":
            if any(entry.hostnames for entry in scope) and not any(
                item.value.lower() in entry.hostnames or item.value.split(".", 1)[0].lower() in entry.hostnames
                for entry in scope
            ):
                out.append(_mismatch(item, f"hostname {item.value} no existe en {label}"))
        elif item.kind in ENDPOINT_KINDS:
            canon = canonical.services(item.kind, item.site)
            if canon and item.value not in canon:
                out.append(
                    _mismatch(
                        item,
                        f"endpoint {item.kind} {item.value} distinto del canónico de {label} ({', '.join(canon)})",
                    )
                )
            bucket = endpoints.setdefault((item.kind, item.site), {})
            bucket.setdefault(item.value, []).append(item)
    out.extend(_conflicts(endpoints))
    out.sort(key=lambda item: (item.file, item.locator, item.kind, item.message))
    return out


def _conflicts(endpoints: dict[tuple[str, str | None], dict[str, list[Observation]]]) -> list[Mismatch]:
    out: list[Mismatch] = []
    for (kind, _site), values in endpoints.items():
        layers = {item.layer for group in values.values() for item in group}
        if len(values) < 2 or len(layers) < 2:
            continue
        for value, group in sorted(values.items()):
            others = sorted(set(values) - {value})
            first = group[0]
            out.append(
                Mismatch(
                    kind="conflict",
                    message=(
                        f"endpoint {kind} {value} en la capa {first.layer} difiere "
                        f"del de otras capas ({', '.join(others)})"
                    ),
                    file=first.file,
                    locator=first.locator,
                    layer=first.layer,
                    site=first.site,
                    cluster=first.cluster,
                )
            )
    return out


def _mismatch(item: Observation, message: str) -> Mismatch:
    return Mismatch(
        kind=item.kind,
        message=f"capa {item.layer}: {message}",
        file=item.file,
        locator=item.locator,
        layer=item.layer,
        site=item.site,
        cluster=item.cluster,
    )


def xref_report(root: Path) -> dict[str, Any]:
    """Cruce completo de un repositorio de datos (solo lectura)."""
    cfg = load_layers(root)
    observations = extract_all(root, cfg)
    mismatches = cross_check(observations, canonical_from_root(root))
    return {
        "layers": [layer.to_dict() for layer in cfg.layers],
        "errors": list(cfg.errors),
        "observations": len(observations),
        "mismatches": [item.to_dict() for item in mismatches],
        "counts": {kind: sum(1 for item in mismatches if item.kind == kind) for kind in (*KINDS, "conflict")},
    }


def shared_values(root: Path) -> dict[str, dict[str, list[str]]]:
    """Valores compartidos por sitio y tipo: canónicos + los de las capas.

    Es lo que compara el modo multi-repo: `{sitio: {kind: [valores]}}`.
    """
    canonical = canonical_from_root(root)
    out: dict[str, dict[str, list[str]]] = {}
    for site_id, entry in canonical.sites.items():
        bucket: dict[str, list[str]] = {
            "cidr": sorted(str(network) for _name, network in entry.subnets),
            "vlan": sorted(str(vlan) for vlan in entry.vlans),
        }
        for kind in ENDPOINT_KINDS:
            bucket[kind] = sorted(entry.services.get(kind) or [])
        out[site_id] = bucket
    for item in extract_all(root):
        if item.kind not in ENDPOINT_KINDS:
            continue
        for site_id in ([item.site] if item.site in out else list(out)):
            values = out[site_id].setdefault(item.kind, [])
            if item.value not in values:
                values.append(item.value)
                values.sort()
    return out


def compare_repos(root_a: Path, root_b: Path, *, label_a: str = "A", label_b: str = "B") -> dict[str, Any]:
    """Diferencias de valores compartidos entre dos repos de datos. No escribe en ninguno."""
    side_a = shared_values(root_a)
    side_b = shared_values(root_b)
    rows: list[dict[str, Any]] = []
    for site_id in sorted(set(side_a) | set(side_b)):
        bucket_a = side_a.get(site_id)
        bucket_b = side_b.get(site_id)
        if bucket_a is None or bucket_b is None:
            rows.append(
                {
                    "site": site_id,
                    "kind": "site",
                    "status": "missing",
                    label_a: bucket_a is not None,
                    label_b: bucket_b is not None,
                    "detail": f"el sitio {site_id} solo está en {label_a if bucket_a else label_b}",
                }
            )
            continue
        for kind in sorted(set(bucket_a) | set(bucket_b)):
            values_a = bucket_a.get(kind) or []
            values_b = bucket_b.get(kind) or []
            if values_a == values_b:
                continue
            rows.append(
                {
                    "site": site_id,
                    "kind": kind,
                    "status": "different",
                    label_a: values_a,
                    label_b: values_b,
                    "detail": f"{kind} en {site_id}: {label_a}={values_a or '—'} vs {label_b}={values_b or '—'}",
                }
            )
    return {"repos": [label_a, label_b], "sites": sorted(set(side_a) | set(side_b)), "differences": rows}


# --------------------------------------------------------------------------------------
# CLI: isot xref
# --------------------------------------------------------------------------------------


def _resolve_against(value: str, config: Any) -> tuple[str, Path]:
    """`--against` admite un id de isot.yaml o una ruta a otro clon local."""
    for entry in getattr(config, "repos", []) or []:
        if entry.id == value:
            return entry.id, entry.path
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise LayersError(f"--against={value!r} no es un id de isot.yaml ni una carpeta existente")
    return path.name, path


def main(argv: list[str] | None = None) -> int:
    """Cruza las capas con el inventario; con `--against`, compara dos repos (solo lectura)."""
    import argparse
    import json
    import sys

    from isot.config import add_repo_arguments, cli_resolve

    parser = argparse.ArgumentParser(
        prog="isot xref",
        description="Coherencia entre las capas de layers.yaml y el inventario canónico (XREF-001).",
    )
    add_repo_arguments(parser)
    parser.add_argument(
        "--against",
        default=None,
        help="Otro repositorio de datos (id de isot.yaml o ruta) para comparar valores compartidos. Solo lectura.",
    )
    parser.add_argument("--format", dest="fmt", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if getattr(args, "all_repos", False):
        print("error: isot xref trabaja sobre un repositorio (usa --repo o --repo-id)", file=sys.stderr)
        return 2
    resolved = cli_resolve(args.root, args.config, repo_id=args.repo_id)
    if resolved is None:
        return 2
    if args.against:
        try:
            label, other = _resolve_against(args.against, resolved.config)
        except LayersError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        report = compare_repos(resolved.repo, other, label_a=resolved.repo_id, label_b=label)
        if args.fmt == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"comparando {resolved.repo_id} con {label} (sin escribir en ninguno)")
            for row in report["differences"]:
                print(f"  [{row['kind']}] {row['detail']}")
            if not report["differences"]:
                print("  sin diferencias en los valores compartidos")
        return 1 if report["differences"] else 0
    report = xref_report(resolved.repo)
    if args.fmt == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if report["mismatches"] or report["errors"] else 0
    for message in report["errors"]:
        print(f"[ERROR] {message}")
    print(f"capas: {len(report['layers'])}  valores leídos: {report['observations']}")
    for item in report["mismatches"]:
        print(f"  [{item['kind']}] {item['file']} ({item['locator']}): {item['message']}")
    if not report["mismatches"]:
        print("  sin desfases entre capas e inventario")
    return 1 if report["mismatches"] or report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
