"""Modelo opcional de fabric: `sites/<sitio>/fabric/*.yaml`.

ASN por rol (spine, leaf, border), mapeo VLAN→VNI, peers BGP externos y
los servidores de syslog/NTP del fabric. Es opcional: un repo que no tenga
la carpeta se comporta igual que antes.

Los ASN de rol se tratan como privados (RFC 6996) salvo `private: false`.
Los peers externos no: su ASN remoto solo se revisa si declaran `private: true`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

from isot.inventory import load_yaml

FABRIC_DIR = "fabric"
ROLES: tuple[str, ...] = ("spine", "leaf", "border")
# RFC 6996. 65535 y 4294967295 quedan fuera (reservados).
PRIVATE_16 = (64512, 65534)
PRIVATE_32 = (4_200_000_000, 4_294_967_294)
ASN_MIN, ASN_MAX = 1, 4_294_967_294
YAML_SUFFIXES = {".yaml", ".yml"}


class FabricError(ValueError):
    """`fabric/` ilegible (mensaje para el usuario)."""


@dataclass
class RoleAsn:
    role: str
    asn: int
    private: bool
    path: str


@dataclass
class VniMap:
    vlan: int
    vni: int
    name: str
    path: str


@dataclass
class Peer:
    name: str
    remote_asn: int
    peer_ip: str
    local_ip: str
    private: bool
    path: str


@dataclass
class Fabric:
    site: str
    path: str
    roles: list[RoleAsn] = field(default_factory=list)
    vxlan: list[VniMap] = field(default_factory=list)
    peers: list[Peer] = field(default_factory=list)
    syslog: list[str] = field(default_factory=list)
    ntp: list[str] = field(default_factory=list)

    def to_context(self) -> dict[str, Any]:
        """Fragmento JSON-serializable para el contexto de render."""
        return {
            "site": self.site,
            "asn": {item.role: item.asn for item in self.roles},
            "roles": [{"role": item.role, "asn": item.asn, "private": item.private} for item in self.roles],
            "vxlan": [{"vlan": item.vlan, "vni": item.vni, "name": item.name} for item in self.vxlan],
            "peers": [
                {
                    "name": item.name,
                    "remote_asn": item.remote_asn,
                    "peer_ip": item.peer_ip,
                    "local_ip": item.local_ip,
                    "private": item.private,
                }
                for item in self.peers
            ],
            "syslog": list(self.syslog),
            "ntp": list(self.ntp),
        }


@dataclass
class FabricIssue:
    code: str  # format | duplicate-vni | unknown-vlan | private-asn
    severity: str
    message: str
    path: str
    site: str


@dataclass
class FabricConfig:
    fabrics: list[Fabric] = field(default_factory=list)
    issues: list[FabricIssue] = field(default_factory=list)

    def for_site(self, site: str) -> Fabric | None:
        found = [item for item in self.fabrics if item.site == site]
        return found[0] if found else None


def asn_is_private(value: int) -> bool:
    return PRIVATE_16[0] <= value <= PRIVATE_16[1] or PRIVATE_32[0] <= value <= PRIVATE_32[1]


def fabric_dir(root: Path, site_rel: str) -> Path:
    return root / site_rel.strip("/") / FABRIC_DIR


def _files(folder: Path) -> list[Path]:
    if not folder.is_dir() or folder.is_symlink():
        return []
    out = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        if path.suffix.lower() not in YAML_SUFFIXES or path.name.startswith("_"):
            continue
        out.append(path)
    return out


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _as_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise FabricError(f"{label} debe ser un entero")
    if not ASN_MIN <= value <= ASN_MAX:
        raise FabricError(f"{label}={value} está fuera de 1..{ASN_MAX}")
    return value


def _role_entry(raw: Any, role: str) -> tuple[int, bool]:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return _as_int(raw, f"roles.{role}"), True
    if isinstance(raw, dict):
        private = True if "private" not in raw else raw.get("private") is True
        return _as_int(raw.get("asn"), f"roles.{role}.asn"), private
    raise FabricError(f"roles.{role} debe ser un ASN o un mapa {{asn, private}}")


def _strings(raw: Any, label: str) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        text = raw.strip()
        return [text] if text else []
    if isinstance(raw, list):
        out = []
        for item in raw:
            text = str(item or "").strip()
            if text:
                out.append(text)
        return out
    raise FabricError(f"{label} debe ser una lista de direcciones")


def _load_file(root: Path, path: Path, site: str) -> Fabric:
    rel = _rel(root, path)
    try:
        data = load_yaml(path)
    except yaml.YAMLError as exc:
        raise FabricError(f"YAML inválido: {str(exc).splitlines()[0]}") from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise FabricError("el archivo debe ser un mapa")
    roles_raw = data.get("roles") or {}
    if not isinstance(roles_raw, dict):
        raise FabricError("roles debe ser un mapa spine/leaf/border")
    unknown = sorted(set(roles_raw) - set(ROLES))
    if unknown:
        raise FabricError(f"roles desconocidos: {', '.join(unknown)} ({', '.join(ROLES)})")
    roles = []
    for role in ROLES:
        if role not in roles_raw:
            continue
        asn, private = _role_entry(roles_raw[role], role)
        roles.append(RoleAsn(role=role, asn=asn, private=private, path=rel))
    vxlan_raw = data.get("vxlan") or []
    if not isinstance(vxlan_raw, list):
        raise FabricError("vxlan debe ser una lista")
    vxlan = []
    for index, item in enumerate(vxlan_raw):
        if not isinstance(item, dict):
            raise FabricError(f"vxlan[{index}] debe ser un mapa")
        try:
            vlan = int(item.get("vlan"))
            vni = int(item.get("vni"))
        except (TypeError, ValueError) as exc:
            raise FabricError(f"vxlan[{index}] necesita vlan y vni enteros") from exc
        if isinstance(item.get("vlan"), bool) or isinstance(item.get("vni"), bool):
            raise FabricError(f"vxlan[{index}] necesita vlan y vni enteros")
        if not 1 <= vlan <= 4094:
            raise FabricError(f"vxlan[{index}].vlan={vlan} está fuera de 1..4094")
        if vni < 1:
            raise FabricError(f"vxlan[{index}].vni={vni} debe ser ≥ 1")
        vxlan.append(VniMap(vlan=vlan, vni=vni, name=str(item.get("name") or ""), path=rel))
    peers_raw = data.get("peers") or []
    if not isinstance(peers_raw, list):
        raise FabricError("peers debe ser una lista")
    peers = []
    for index, item in enumerate(peers_raw):
        if not isinstance(item, dict):
            raise FabricError(f"peers[{index}] debe ser un mapa")
        name = str(item.get("name") or "").strip()
        if not name:
            raise FabricError(f"peers[{index}] no tiene name")
        remote = _as_int(item.get("remote_asn"), f"peers[{index}].remote_asn")
        peer_ip = str(item.get("peer_ip") or "").strip()
        if not peer_ip:
            raise FabricError(f"peers[{index}] no tiene peer_ip")
        private = item.get("private") is True
        peers.append(
            Peer(
                name=name,
                remote_asn=remote,
                peer_ip=peer_ip,
                local_ip=str(item.get("local_ip") or "").strip(),
                private=private,
                path=rel,
            )
        )
    return Fabric(
        site=site,
        path=rel,
        roles=roles,
        vxlan=vxlan,
        peers=peers,
        syslog=_strings(data.get("syslog"), "syslog"),
        ntp=_strings(data.get("ntp"), "ntp"),
    )


def _merge(site: str, parts: list[Fabric]) -> Fabric:
    """Un sitio puede partir el fabric en varios YAML: se leen juntos."""
    head = parts[0]
    fabric = Fabric(site=site, path=head.path)
    for part in parts:
        fabric.roles.extend(part.roles)
        fabric.vxlan.extend(part.vxlan)
        fabric.peers.extend(part.peers)
        fabric.syslog.extend(part.syslog)
        fabric.ntp.extend(part.ntp)
    return fabric


def load_fabrics(root: Path, sites: Iterable[Any]) -> FabricConfig:
    """Lee `sites/<sitio>/fabric/` de cada sitio. Los errores de formato quedan en `issues`."""
    cfg = FabricConfig()
    for site in sites:
        site_id = str(getattr(site, "id", "") or "")
        rel = str(getattr(site, "rel_path", "") or f"sites/{site_id}")
        folder = fabric_dir(root, rel)
        parts: list[Fabric] = []
        for path in _files(folder):
            try:
                parts.append(_load_file(root, path, site_id))
            except FabricError as exc:
                cfg.issues.append(
                    FabricIssue(
                        code="format",
                        severity="error",
                        message=f"{_rel(root, path)}: {exc}",
                        path=_rel(root, path),
                        site=site_id,
                    )
                )
        if parts:
            cfg.fabrics.append(_merge(site_id, parts))
    return cfg


def topology_vlans(topology: dict[str, Any] | None) -> set[int] | None:
    """VLANs declaradas. None si la topología no lista ninguna (no se inventa)."""
    if not isinstance(topology, dict):
        return None
    found: set[int] = set()
    for vlan in topology.get("vlans") or []:
        if isinstance(vlan, dict):
            try:
                found.add(int(vlan.get("id")))
            except (TypeError, ValueError):
                continue
    for subnet in topology.get("subnets") or []:
        if isinstance(subnet, dict) and subnet.get("vlan") not in (None, ""):
            try:
                found.add(int(subnet.get("vlan")))
            except (TypeError, ValueError):
                continue
    return found or None


def check_fabric(fabric: Fabric, vlans: set[int] | None) -> list[FabricIssue]:
    """VNI duplicado, VLAN ausente en la topología y ASN de rol fuera del rango privado."""
    issues: list[FabricIssue] = []
    seen: dict[int, VniMap] = {}
    for item in fabric.vxlan:
        previous = seen.get(item.vni)
        if previous is not None:
            issues.append(
                FabricIssue(
                    code="duplicate-vni",
                    severity="error",
                    message=(
                        f"VNI {item.vni} duplicado (VLAN {previous.vlan}"
                        f"{' ' + previous.name if previous.name else ''} y VLAN {item.vlan}"
                        f"{' ' + item.name if item.name else ''})"
                    ),
                    path=item.path,
                    site=fabric.site,
                )
            )
        else:
            seen[item.vni] = item
        if vlans is not None and item.vlan not in vlans:
            issues.append(
                FabricIssue(
                    code="unknown-vlan",
                    severity="error",
                    message=f"VLAN {item.vlan} del VNI {item.vni} no está en la topología del sitio",
                    path=item.path,
                    site=fabric.site,
                )
            )
    for role in fabric.roles:
        if role.private and not asn_is_private(role.asn):
            issues.append(
                FabricIssue(
                    code="private-asn",
                    severity="warning",
                    message=(
                        f"ASN {role.asn} del rol {role.role} está fuera del rango privado "
                        f"({PRIVATE_16[0]}-{PRIVATE_16[1]} o {PRIVATE_32[0]}-{PRIVATE_32[1]}); "
                        "declara private: false si el ASN es público a propósito"
                    ),
                    path=role.path,
                    site=fabric.site,
                )
            )
    for peer in fabric.peers:
        if peer.private and not asn_is_private(peer.remote_asn):
            issues.append(
                FabricIssue(
                    code="private-asn",
                    severity="warning",
                    message=(
                        f"ASN remoto {peer.remote_asn} del peer {peer.name} está fuera del rango privado "
                        "y el peer declara private: true"
                    ),
                    path=peer.path,
                    site=fabric.site,
                )
            )
    return issues


def fabric_context(root: Path, site_id: str, sites: Iterable[Any]) -> dict[str, Any] | None:
    """Contexto de render del fabric de un sitio, o None si no declara la carpeta."""
    fabric = load_fabrics(root, sites).for_site(site_id)
    return fabric.to_context() if fabric is not None else None
