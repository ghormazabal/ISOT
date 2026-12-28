"""Ficha de sitio y extras de clúster para la UI de operación.

Solo lectura. Junta topología, fabric, hardening, VIPs, hosts por VLAN,
despliegue, procedimientos, evidencias, deriva observada, insumos que
caducan y los YAML de configuración del clúster. Sin carpeta opcional el
bloque sale vacío: no se inventa inventario.
"""

from __future__ import annotations

import ipaddress
from datetime import date
from pathlib import Path
from typing import Any

from isot.artifacts import cluster_config_files, parse_artifacts
from isot.deployments import load_deployments
from isot.drift import observed_diffs
from isot.evidence import load_evidence
from isot.fabric import load_fabrics
from isot.hardening import load_hardening
from isot.inventory import Site, iter_yaml_files, load_catalog, load_yaml, site_by_id
from isot.procedures import Procedure, load_procedures


def _ip_only(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text.split("/", 1)[0].strip()


def _vlan_id(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _strings(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        text = raw.strip()
        return [text] if text else []
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item or "").strip()]
    return []


def _services(topology: dict[str, Any]) -> dict[str, list[str]]:
    raw = topology.get("services") if isinstance(topology.get("services"), dict) else {}
    site = topology.get("site") if isinstance(topology.get("site"), dict) else {}
    out: dict[str, list[str]] = {}
    for key in ("syslog", "ntp", "dns"):
        values = _strings(raw.get(key))
        if not values and key == "ntp":
            values = _strings(site.get("ntp_servers"))
        if not values and key == "dns":
            values = _strings(site.get("dns_servers"))
        out[key] = values
    proxy = raw.get("http_proxy") or site.get("http_proxy")
    if proxy:
        out["http_proxy"] = _strings(proxy)
    return out


def _named_endpoints(metallb: dict[str, Any]) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def take(name: str, value: Any) -> None:
        ip = _ip_only(value)
        if not ip:
            return
        key = (name, ip)
        if key in seen:
            return
        seen.add(key)
        found.append({"name": name, "ip": ip})

    vips = metallb.get("vips")
    if isinstance(vips, dict):
        for name, value in vips.items():
            take(str(name), value)
    elif isinstance(vips, list):
        for index, item in enumerate(vips):
            if isinstance(item, dict):
                label = str(item.get("name") or item.get("id") or f"vip-{index + 1}")
                take(label, item.get("ip") or item.get("address") or item.get("vip"))
            else:
                take(f"vip-{index + 1}", item)
    services = metallb.get("services")
    if isinstance(services, dict):
        for name, value in services.items():
            take(str(name), value)
    return found


def _ip_in_token(ip: str, token: str) -> bool:
    text = str(token or "").strip()
    if not text or not ip:
        return False
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if "-" in text and "/" not in text:
        start_text, end_text = text.split("-", 1)
        try:
            start = ipaddress.ip_address(start_text.strip())
            end = ipaddress.ip_address(end_text.strip())
        except ValueError:
            return False
        return start <= address <= end
    try:
        if "/" in text:
            return address in ipaddress.ip_network(text, strict=False)
        return address == ipaddress.ip_address(text)
    except ValueError:
        return False


def _pool_for_ip(ip: str, pools: list[Any]) -> dict[str, Any] | None:
    for pool in pools:
        if not isinstance(pool, dict):
            continue
        for token in pool.get("addresses") or []:
            if _ip_in_token(ip, str(token)):
                return pool
    return None


def _subnet_vlan(topology: dict[str, Any], subnet_name: str | None) -> int | None:
    if not subnet_name:
        return None
    for subnet in topology.get("subnets") or []:
        if isinstance(subnet, dict) and str(subnet.get("name") or "") == subnet_name:
            return _vlan_id(subnet.get("vlan"))
    for vlan in topology.get("vlans") or []:
        if isinstance(vlan, dict) and str(vlan.get("subnet") or "") == subnet_name:
            return _vlan_id(vlan.get("id"))
    return None


def _subnet_for_ip(topology: dict[str, Any], ip: str) -> dict[str, Any] | None:
    for subnet in topology.get("subnets") or []:
        if not isinstance(subnet, dict):
            continue
        cidr = str(subnet.get("cidr") or "").strip()
        if cidr and _ip_in_token(ip, cidr):
            return subnet
    return None


def cluster_vips(cluster: dict[str, Any], topology: dict[str, Any]) -> list[dict[str, Any]]:
    metallb = cluster.get("metallb") if isinstance(cluster.get("metallb"), dict) else {}
    pools = metallb.get("pools") if isinstance(metallb.get("pools"), list) else []
    rows: list[dict[str, Any]] = []
    for item in _named_endpoints(metallb):
        pool = _pool_for_ip(item["ip"], pools)
        subnet_name = str(pool.get("subnet") or "") if pool else ""
        matched = None if subnet_name else _subnet_for_ip(topology, item["ip"])
        if not subnet_name and matched is not None:
            subnet_name = str(matched.get("name") or "")
        vlan = _subnet_vlan(topology, subnet_name) if subnet_name else None
        if vlan is None and matched is not None:
            vlan = _vlan_id(matched.get("vlan"))
        rows.append(
            {
                "name": item["name"],
                "ip": item["ip"],
                "pool": str(pool.get("name") or "") if pool else None,
                "subnet": subnet_name or None,
                "vlan": vlan,
                "mode": metallb.get("mode") or None,
            }
        )
    return rows


def _hosts_by_vlan(site: Site) -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = {}
    for path in iter_yaml_files(site.devices_dir):
        data = load_yaml(path)
        if not isinstance(data, dict):
            continue
        hostname = str(data.get("hostname") or path.stem)
        entries: list[tuple[Any, Any, Any]] = []
        for iface in data.get("networking") or []:
            if isinstance(iface, dict):
                entries.append((iface.get("vlan"), iface.get("ip"), iface.get("interface") or iface.get("name")))
        oob = data.get("oob") if isinstance(data.get("oob"), dict) else None
        if oob:
            entries.append((oob.get("vlan"), oob.get("ip"), "oob"))
        for vlan_raw, ip_raw, iface_raw in entries:
            vlan = _vlan_id(vlan_raw)
            ip = _ip_only(ip_raw)
            if vlan is None or not ip:
                continue
            grouped.setdefault(str(vlan), []).append(
                {
                    "hostname": hostname,
                    "ip": ip,
                    "interface": str(iface_raw or "—"),
                }
            )
    for rows in grouped.values():
        rows.sort(key=lambda item: (item["hostname"], item["interface"], item["ip"]))
    return grouped


def _procedure_dict(item: Procedure) -> dict[str, Any]:
    return {
        "id": item.id,
        "path": item.path,
        "site": item.site,
        "cluster": item.cluster,
        "phase": item.phase,
        "deployment": item.deployment,
        "rollback": item.rollback,
        "steps": [
            {
                "id": step.id,
                "title": step.title,
                "phase": step.phase,
                "components": list(step.components),
                "prechecks": list(step.prechecks),
                "postchecks": list(step.postchecks),
            }
            for step in item.steps
        ],
    }


def _load_topology(site: Site) -> dict[str, Any]:
    path = site.topology_path
    if not path.is_file():
        return {}
    data = load_yaml(path)
    return data if isinstance(data, dict) else {}


def _cluster_docs(site: Site) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for path in iter_yaml_files(site.clusters_dir):
        data = load_yaml(path)
        if isinstance(data, dict):
            docs.append(data)
    return docs


def site_ficha(root: Path, site_id: str) -> dict[str, Any]:
    sites, _ = load_catalog(root)
    site = site_by_id(sites, site_id)
    if site is None:
        raise KeyError(site_id)
    topology = _load_topology(site)
    fabrics = load_fabrics(root, [site])
    fabric = fabrics.for_site(site_id)
    hardening_docs, _issues = load_hardening(root, [site])
    hardening = next((item for item in hardening_docs if item.site == site_id), None)
    clusters = []
    vip_rows: list[dict[str, Any]] = []
    for data in _cluster_docs(site):
        name = str(data.get("cluster_name") or data.get("name") or "")
        if not name:
            continue
        clusters.append(
            {
                "name": name,
                "kind": data.get("kind"),
                "status": data.get("status"),
                "description": data.get("description"),
                "template_ref": data.get("template_ref"),
            }
        )
        for vip in cluster_vips(data, topology):
            vip_rows.append({"cluster": name, **vip})
    deployments = [
        item.to_dict()
        for item in load_deployments(root).deployments
        if item.site == site_id
    ]
    procedures = [
        _procedure_dict(item)
        for item in load_procedures(root)[0]
        if item.site == site_id
    ]
    evidence = [
        {
            "id": run.id,
            "date": run.date,
            "tool": run.tool,
            "report": run.report,
            "result": run.result,
            "commit": run.commit,
            "note": run.note,
        }
        for run in load_evidence(root).runs
        if run.site in (None, site_id)
    ]
    subnets = []
    for subnet in topology.get("subnets") or []:
        if not isinstance(subnet, dict) or not subnet.get("name"):
            continue
        subnets.append(
            {
                "name": subnet.get("name"),
                "cidr": subnet.get("cidr"),
                "vlan": _vlan_id(subnet.get("vlan")),
                "gateway": subnet.get("gateway"),
                "description": subnet.get("description"),
            }
        )
    return {
        "site": site_id,
        "services": _services(topology),
        "subnets": subnets,
        "gaps": [str(item) for item in (topology.get("gaps") or []) if str(item).strip()],
        "fabric": fabric.to_context() if fabric is not None else None,
        "hardening": (
            {
                "path": hardening.path,
                "mode": hardening.mode,
                "syslog": list(hardening.syslog),
                "ntp": list(hardening.ntp),
            }
            if hardening is not None
            else None
        ),
        "clusters": clusters,
        "vips": vip_rows,
        "hosts_by_vlan": _hosts_by_vlan(site),
        "deployments": deployments,
        "procedures": procedures,
        "evidence": evidence,
    }


def cluster_ops(root: Path, site_id: str, cluster_name: str) -> dict[str, Any]:
    sites, _ = load_catalog(root)
    site = site_by_id(sites, site_id)
    topology = _load_topology(site) if site is not None else {}
    cluster_path = (site.clusters_dir / f"{cluster_name}.yaml") if site is not None else None
    cluster = load_yaml(cluster_path) if cluster_path is not None and cluster_path.is_file() else {}
    if not isinstance(cluster, dict):
        cluster = {}
    deployment = load_deployments(root).for_scope(site_id, cluster_name)
    procedures = [
        _procedure_dict(item)
        for item in load_procedures(root)[0]
        if item.site == site_id and item.cluster in (None, cluster_name)
    ]
    observed = [
        item
        for item in observed_diffs(root)
        if item.get("site") == site_id and item.get("cluster") == cluster_name
    ]
    registries = cluster.get("registries") if isinstance(cluster.get("registries"), dict) else None
    artifacts, artifact_errors = parse_artifacts(
        cluster.get("artifacts"),
        where=f"sites/{site_id}/clusters/{cluster_name}.yaml: artifacts",
    )
    as_of = date.today()
    return {
        "status": cluster.get("status"),
        "vips": cluster_vips(cluster, topology),
        "registries": registries,
        "deployment": deployment.to_dict() if deployment is not None else None,
        "procedures": procedures,
        "observed": observed,
        "artifacts": [item.to_dict(as_of=as_of) for item in artifacts],
        "artifact_errors": artifact_errors,
        "config_files": cluster_config_files(root, site_id, cluster_name, cluster, deployment),
    }
