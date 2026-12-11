"""JSON Schema de los renders: contexto (context_version 1), template.yaml y renders.yaml.

Los genera `python -m isot.schemas --write` junto con los del inventario.
"""

from __future__ import annotations

from typing import Any

DRAFT = "https://json-schema.org/draft/2020-12/schema"
ID_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,62}$"


def _s(description: str, *, nullable: bool = True) -> dict[str, Any]:
    return {"type": ["string", "null"] if nullable else "string", "description": description}


def _arr(items: dict[str, Any], description: str) -> dict[str, Any]:
    return {"type": "array", "items": items, "description": description}


def _status(scope: str) -> dict[str, Any]:
    from isot.lifecycle import STATUSES

    return {
        "enum": list(STATUSES),
        "description": (
            f"Ciclo de vida de {scope} (opcional): template | draft | active | canary | deprecated. "
            "La higiene la revisa LIFE-001."
        ),
    }


def _obj(props: dict[str, Any], description: str, *, required: list[str] | None = None, extra: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "description": description, "properties": props}
    if required:
        out["required"] = required
    if not extra:
        out["additionalProperties"] = False
    return out


def render_context_schema() -> dict[str, Any]:
    vlan = {"type": ["integer", "string", "null"], "description": "Id de VLAN (entero si se puede)."}
    subnet = _obj(
        {
            "name": _s("Nombre de la subred (topology/index.yaml subnets[].name)."),
            "cidr": _s("CIDR, p.ej. 10.0.0.0/24."),
            "prefix": {"type": ["integer", "null"], "description": "Longitud de prefijo del CIDR."},
            "netmask": _s("Máscara del CIDR."),
            "vlan": vlan,
            "gateway": _s("Gateway."),
            "vrf": _s("VRF."),
            "mtu": {"type": ["integer", "string", "null"]},
            "description": _s("Descripción."),
        },
        "Subred del sitio.",
    )
    interface = _obj(
        {
            "name": _s("Nombre lógico (networking[].interface)."),
            "parent": _s("Bond/NIC padre (VLAN sobre parent)."),
            "vlan": vlan,
            "ip": _s("IP con prefijo tal como está en el inventario."),
            "address": _s("IP sin prefijo."),
            "prefix": {"type": ["integer", "null"], "description": "Prefijo de la IP o, si falta, el de la subred de su VLAN."},
            "gateway": _s("Gateway declarado en la interfaz."),
            "network": _s("Red lógica (VMs)."),
            "subnet": _s("Nombre de la subred de su VLAN."),
            "subnet_cidr": _s("CIDR de la subred de su VLAN."),
            "nad": _s("NAD (namespace/nombre) para VMs KubeVirt."),
            "mtu": {"type": ["integer", "string", "null"]},
            "mac": _s("MAC."),
            "connected_to": {"type": ["object", "null"], "properties": {"device": _s("Peer."), "port": _s("Puerto del peer.")}},
        },
        "Interfaz (devices[].networking[] normalizada).",
    )
    bond = _obj(
        {
            "name": _s("Nombre del bond."),
            "mode": _s("Modo (si está documentado)."),
            "mtu": {"type": ["integer", "string", "null"]},
            "members": _arr({"type": "string"}, "NICs miembro (members/interfaces)."),
            "allowed_vlans": _arr({"type": "integer"}, "VLANs permitidas (rangos expandidos)."),
            "extra_host_vlans": _arr({"type": "integer"}, "VLANs extra del host."),
            "leaf_pc": {"type": "object", "additionalProperties": {"type": ["string", "null"]}, "description": "leaf → PortChannel."},
            "note": _s("Nota."),
        },
        "Bond del dispositivo.",
    )
    device = _obj(
        {
            "hostname": _s("Hostname tal cual.", nullable=False),
            "name": _s("Hostname en minúsculas (útil para nombres de archivo).", nullable=False),
            "site": _s("Sitio.", nullable=False),
            "role": _s("Rol."),
            "kind": _s("baremetal | vm | network | …"),
            "k8s_roles": _arr({"type": "string"}, "Roles Kubernetes."),
            "cluster": _s("cluster_ref."),
            "os": _s("SO."),
            "vendor": _s("Fabricante."),
            "model": _s("Modelo."),
            "labels": {"type": "object", "description": "labels del YAML."},
            "bonds": _arr(bond, "Bonds."),
            "interfaces": _arr(interface, "Interfaces."),
            "oob": {"type": ["object", "null"], "properties": {"type": _s("bmc…"), "ip": _s("IP OOB.")}},
            "primary_ip": _s("Primera IP declarada."),
            "hypervisor": {"type": ["object", "null"], "description": "VMs: cluster/namespace/device del hypervisor."},
            "resources": {"type": ["object", "null"], "description": "VMs: vcpu, memory, disk…"},
            "path": _s("Ruta del YAML en el repo de datos."),
            "raw": {"type": "object", "description": "YAML original con secretos reemplazados por <redacted>."},
        },
        "Dispositivo (YAML bajo sites/<id>/devices/).",
        required=["hostname", "name", "site", "kind", "bonds", "interfaces"],
    )
    nad = _obj(
        {
            "namespace": _s("Namespace."),
            "name": _s("Nombre."),
            "type": _s("macvlan | macvtap | bridge | vlan | …"),
            "master": _s("Interfaz master."),
            "bridge": _s("Bridge (type bridge)."),
            "vlan": vlan,
            "mtu": {"type": ["integer", "string", "null"]},
            "ipam": _s("IPAM (p.ej. whereabouts)."),
            "subnet": _s("Subred referida."),
            "cidr": _s("CIDR de esa subred."),
            "gateway": _s("Gateway de esa subred."),
        },
        "NetworkAttachmentDefinition documentado en el clúster.",
    )
    pool = _obj(
        {
            "name": _s("Nombre del pool."),
            "addresses": _arr({"type": "string"}, "Rangos o CIDRs."),
            "auto_assign": {"type": ["boolean", "null"]},
            "subnet": _s("Subred."),
            "l2_interfaces": _arr({"type": "string"}, "Interfaces L2."),
        },
        "Pool MetalLB.",
    )
    chart = _obj(
        {
            "name": _s("Release (charts[].name del cluster-template).", nullable=False),
            "chart": _s("Nombre del chart."),
            "repo": _s("Repo/registry del chart."),
            "version": _s("Versión fijada (null si falta: K8S-VER-003)."),
            "namespace": _s("Namespace del release."),
            "order": {"type": ["integer", "number", "null"], "description": "Orden declarado en el template."},
            "depends_on": _arr({"type": "string"}, "Releases de los que depende."),
            "values_source": _s("ref | inline | missing."),
            "values_strategy": _s("merge | replace (la que se aplicó)."),
            "replace_keys": _arr({"type": "string"}, "Bloques reemplazados enteros."),
            "has_override": {"type": ["boolean", "null"], "description": "El clúster declara values_overrides para este release."},
            "values": {"type": "object", "description": "Values efectivos del release (sin secretos)."},
            "error": _s("Problema al cargar los values, si hubo."),
        },
        "Release del cluster-template con su values efectivo.",
    )
    component = _obj(
        {
            "id": _s("Id del componente.", nullable=False),
            "tool": _s("helm | gitops | kubectl | ansible."),
            "phase": _s("bootstrap | day-1 | day-2 | cutover."),
            "owner": _s("Controlador dueño (gitops, fleet, managedchart, helm, kubectl, ansible, manual)."),
            "version": _s("Versión fijada del chart/imagen."),
            "release": _s("Release del cluster-template, si aplica."),
            "source": _s("Origen (chart, values, manifiesto, playbook)."),
            "namespace": _s("Namespace."),
            "depends_on": _arr({"type": "string"}, "Componentes de los que depende."),
            "inputs": _arr({"type": "string"}, "Entradas externas que lo pisan (ids de inputs)."),
            "hosts": _arr({"type": "string"}, "Hostnames del inventario."),
            "groups": _arr({"type": "string"}, "Grupos de inventario (Ansible)."),
            "status": _s("template | draft | active | canary | deprecated."),
            "description": _s("Descripción."),
        },
        "Componente del modelo de despliegue.",
    )
    deployment = _obj(
        {
            "id": _s("Id (nombre del archivo).", nullable=False),
            "path": _s("Ruta de deployments/<id>.yaml."),
            "site": _s("Sitio."),
            "cluster": _s("Clúster."),
            "status": _s("template | draft | active | canary | deprecated."),
            "description": _s("Descripción."),
            "phases": _arr({"type": "object"}, "Fases declaradas con su depends_on."),
            "phase_order": _arr({"type": "string"}, "Fases en orden topológico."),
            "components": _arr(component, "Componentes tal como se declaran."),
            "ordered": _arr(component, "Componentes en orden de aplicación (fases + depends_on)."),
            "inputs": _arr({"type": "object"}, "Entradas externas declaradas."),
            "precedence": _arr({"type": "object"}, "Entradas de menor a mayor precedencia."),
            "cycles": {"type": "array", "description": "Ciclos de dependencias detectados (DEP-002)."},
        },
        "Modelo de despliegue (deployments/<sitio|clúster>.yaml).",
    )
    cluster = _obj(
        {
            "name": _s("Nombre.", nullable=False),
            "site": _s("Sitio.", nullable=False),
            "kind": _s("kubernetes | ceph | …"),
            "distro": _s("Distribución."),
            "version": _s("Versión."),
            "template_ref": _s("cluster-template."),
            "pod_cidr": _s("CIDR de pods."),
            "service_cidr": _s("CIDR de servicios."),
            "cni": {"description": "Bloque cni tal cual (string u objeto)."},
            "nads": _arr(nad, "NADs."),
            "metallb": _obj(
                {
                    "version": _s("Versión."),
                    "mode": _s("L2 | BGP."),
                    "pools": _arr(pool, "Pools."),
                    "services": {"type": "object", "additionalProperties": {"type": "string"}, "description": "servicio → IP."},
                },
                "MetalLB.",
            ),
            "vips": _arr({"type": "string"}, "VIPs (metallb.vips + IPs de metallb.services)."),
            "nodes": _arr(
                _obj(
                    {
                        "hostname": _s("Hostname."),
                        "k8s_name": _s("Nombre del nodo en Kubernetes."),
                        "roles": _arr({"type": "string"}, "Roles."),
                        "internal_ip": _s("InternalIP."),
                    },
                    "Nodo.",
                ),
                "Nodos (cluster.nodes).",
            ),
            "members": _arr({"type": "string"}, "Hostnames de los devices del clúster."),
            "namespaces": _arr({"type": "string"}, "Namespaces conocidos."),
            "helm_values": {"type": "object", "description": "Values efectivos (template + values_overrides), sin secretos."},
            "charts": _arr({"$ref": "#/$defs/chart"}, "Releases del cluster-template con su values efectivo."),
            "vms": _arr({"$ref": "#/$defs/device"}, "VMs KubeVirt alojadas en este clúster."),
            "path": _s("Ruta del YAML."),
            "raw": {"type": "object", "description": "YAML original (sin secretos)."},
        },
        "Clúster (sites/<id>/clusters/*.yaml).",
        required=["name", "site", "nads", "metallb", "nodes", "members"],
    )
    site = _obj(
        {
            "id": _s("Id.", nullable=False),
            "name": _s("Nombre.", nullable=False),
            "description": _s("Descripción."),
            "operator": _s("Operador."),
            "domain": _s("Dominio."),
            "infra_range": _s("Rango de infraestructura."),
            "vlan_range": _s("Rango de VLANs."),
            "dns_servers": _arr({"type": "string"}, "DNS."),
            "dns_search": _arr({"type": "string"}, "Dominios de búsqueda."),
            "ntp_servers": _arr({"type": "string"}, "NTP."),
            "http_proxy": _s("Proxy HTTP."),
            "https_proxy": _s("Proxy HTTPS (o el HTTP)."),
            "no_proxy": _s("NO_PROXY."),
            "subnets": _arr({"$ref": "#/$defs/subnet"}, "Subredes."),
            "vlans": _arr(
                _obj({"id": vlan, "name": _s("Nombre."), "subnet": _s("Subred.")}, "VLAN."), "VLANs."
            ),
        },
        "Sitio (sites.yaml + topology/index.yaml).",
        required=["id", "name", "subnets", "vlans"],
    )
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/render-context",
        "title": "Contexto de render ISoT (context_version 1)",
        "description": (
            "Variables que ve un template de render. Además: funciones subnet(name), subnet_by_vlan(vlan), "
            "device(hostname) y, en outputs per_item, `item` e `index`; en single con for_each, `items`. "
            "Ver docs/llm/RENDERS.md."
        ),
        "type": "object",
        "required": ["context_version", "site", "subnets", "vlans", "devices", "site_devices", "clusters", "cluster", "params"],
        "properties": {
            "context_version": {"const": 1},
            "site": {"$ref": "#/$defs/site"},
            "subnets": _arr({"$ref": "#/$defs/subnet"}, "= site.subnets"),
            "vlans": {"type": "array", "description": "= site.vlans"},
            "devices": _arr({"$ref": "#/$defs/device"}, "Devices del ámbito: los del clúster de la instancia o, sin clúster, todos los del sitio."),
            "site_devices": _arr({"$ref": "#/$defs/device"}, "Todos los devices del sitio."),
            "clusters": _arr({"$ref": "#/$defs/cluster"}, "Clústeres del sitio."),
            "cluster": {"oneOf": [{"$ref": "#/$defs/cluster"}, {"type": "null"}], "description": "Clúster de la instancia (scope cluster) o null."},
            "vms": _arr({"$ref": "#/$defs/device"}, "VMs (del clúster si hay, si no del sitio)."),
            "fabric": {
                "oneOf": [{"$ref": "#/$defs/fabric"}, {"type": "null"}],
                "description": "Modelo sites/<sitio>/fabric/ (ASN, VXLAN/VNI, peers, syslog, NTP) o null si el sitio no lo declara.",
            },
            "deployment": {
                "oneOf": [{"$ref": "#/$defs/deployment"}, {"type": "null"}],
                "description": "Modelo de despliegue del clúster (o del sitio si no hay uno por clúster); null si no existe deployments/.",
            },
            "deployments": _arr({"$ref": "#/$defs/deployment"}, "Modelos de despliegue del sitio."),
            "params": {"type": "object", "description": "template.params con los params de la instancia encima."},
            "instance": {"type": "object", "properties": {"id": _s("Id."), "site": _s("Sitio."), "cluster": _s("Clúster.")}},
            "template": {"type": "object", "properties": {"id": _s("Id."), "version": _s("Versión."), "scope": _s("Scope.")}},
        },
        "$defs": {
            "site": site,
            "subnet": subnet,
            "device": device,
            "cluster": cluster,
            "chart": chart,
            "component": component,
            "deployment": deployment,
            "fabric": _obj(
                {
                    "site": _s("Id del sitio.", nullable=False),
                    "asn": {"type": "object", "description": "rol → ASN (spine, leaf, border)."},
                    "roles": _arr({"type": "object"}, "ASN por rol, con private."),
                    "vxlan": _arr({"type": "object"}, "Mapeo VLAN → VNI."),
                    "peers": _arr({"type": "object"}, "Peers BGP externos (remote_asn, peer_ip)."),
                    "syslog": _arr(_s("Servidor de syslog."), "Syslog del fabric."),
                    "ntp": _arr(_s("Servidor NTP."), "NTP del fabric."),
                },
                "Fabric opcional del sitio.",
            ),
        },
    }


def render_template_schema() -> dict[str, Any]:
    output = _obj(
        {
            "template": {"type": "string", "description": "Archivo .j2 de la carpeta del template."},
            "mode": {"enum": ["single", "per_item"], "description": "single: un archivo. per_item: un archivo por elemento de for_each."},
            "path": {"type": "string", "description": "Ruta de salida relativa (Jinja; en per_item usa item.*)."},
            "for_each": {"type": "string", "description": "Expresión Jinja que devuelve la lista (sobrescribe la del template)."},
            "where": {"type": "string", "description": "Expresión Jinja por item; false lo descarta."},
            "header": {"type": "boolean", "description": "Cabecera '# GENERATED BY ISoT — DO NOT EDIT' (por defecto en .yaml/.conf/.txt…)."},
            "description": {"type": "string"},
        },
        "Una salida del template.",
        required=["template", "path"],
        extra=False,
    )
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/render-template",
        "title": "Template de render ISoT (manifest-templates/<id>/template.yaml)",
        "type": "object",
        "additionalProperties": False,
        "required": ["outputs"],
        "properties": {
            "id": {"type": "string", "pattern": ID_PATTERN, "description": "Igual al nombre de la carpeta."},
            "version": {"type": ["integer", "string"], "description": "Versión del template (queda en el sidecar)."},
            "description": {"type": "string"},
            "scope": {"enum": ["site", "cluster", "device"], "description": "cluster exige instance.cluster; device ≈ per_item sobre devices."},
            "for_each": {"type": "string", "description": "Expresión Jinja por defecto para per_item (y `items` en single)."},
            "where": {"type": "string", "description": "Filtro por item por defecto."},
            "params": {"type": "object", "description": "Parámetros con su valor por defecto."},
            "tags": {"type": "array", "items": {"type": "string"}},
            "status": _status("este template de render"),
            "outputs": {"type": "array", "items": output, "minItems": 1},
            "output": output,
        },
    }


def renders_config_schema() -> dict[str, Any]:
    instance = _obj(
        {
            "id": {"type": "string", "pattern": ID_PATTERN},
            "template": {"type": "string", "pattern": ID_PATTERN, "description": "Id del template de render."},
            "site": {"type": "string", "description": "Sitio (en sites/<id>/renders.yaml es implícito)."},
            "cluster": {"type": ["string", "null"]},
            "target_dir": {"type": ["string", "null"], "description": "Carpeta destino propia, dentro de este mismo repo de datos (por defecto la target_dir global)."},
            "dir": {"type": ["string", "null"], "description": "Subcarpeta dentro de la carpeta destino (por defecto <site>/<cluster o site>/<template>)."},
            "params": {"type": "object"},
            "enabled": {"type": "boolean"},
            "description": {"type": "string"},
            "status": _status("esta instancia"),
        },
        "Instancia de render.",
        required=["template"],
        extra=False,
    )
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/renders",
        "title": "renders.yaml del repositorio de datos",
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "version": {"const": 1},
            "target_dir": {"type": "string", "description": "Carpeta destino por defecto, dentro de este mismo repo de datos (rendered). ISoT nunca escribe en otro repositorio."},
            "instances": {"type": "array", "items": instance},
        },
    }


def render_schemas() -> dict[str, dict[str, Any]]:
    return {
        "render-context.schema.json": render_context_schema(),
        "render-template.schema.json": render_template_schema(),
        "renders.schema.json": renders_config_schema(),
    }
