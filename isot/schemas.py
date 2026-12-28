"""JSON Schema del repositorio de datos, generados desde las reglas del código.

`python -m isot.schemas --write` regenera `schemas/*.schema.json`;
`--check` falla si no están al día (lo corre pytest). Las constantes (severidades
de override, valores de connection_rules, formato de `_ingest/`) se importan de
los módulos que las usan, para que el schema y el validador no se separen.

Los schemas son **permisivos**: describen los campos que ISoT lee y su tipo,
pero aceptan claves adicionales (el modelo es abierto: lo que no se reconoce se
muestra como «otros atributos»). `isot validate --schemas` los aplica a un
repositorio (requiere `jsonschema`, extra `[schemas]`).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterator

from isot import ingest
from isot.cabling import ARCH_COLLAPSED, ARCH_CUSTOM, ARCH_SPINE_LEAF, ATTACH_KINDS, PAIR_POLICIES
from isot.artifacts import ARTIFACT_KINDS, ROTATIONS
from isot.deployments import DEPLOYMENTS_DIR, INPUT_KINDS, OWNERS, PHASES, TOOLS
from isot.evidence import EVIDENCE_DIR, RESULTS
from isot.fabric import FABRIC_DIR, ROLES
from isot.hardening import HARDENING_DIR, MODES, VARS_NAMES
from isot.helm import VALUES_STRATEGIES
from isot.inventory import iter_template_files, iter_yaml_files, load_catalog, load_yaml
from isot.layers import DIALECTS, LAYERS_FILE, OBSERVED_DIR, SERVICE_KEYS
from isot.lifecycle import DRAFT_MAX_DAYS, STATUSES
from isot.procedures import PROCEDURES_DIR
from isot.paths import tool_root
from isot.rules.model import OVERRIDE_SEVERITIES

DRAFT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_DIR = "schemas"
NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
# Hostname: lo que acepta la API (SAFE_NAME) y el wizard.
HOSTNAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$"
IP_PATTERN = r"^[0-9A-Fa-f:.]+(/[0-9]{1,3})?$"


def _str(description: str | None = None, *, nullable: bool = True, **extra: Any) -> dict[str, Any]:
    """Texto. Por defecto admite null: un dato desconocido puede quedar vacío."""
    out: dict[str, Any] = {"type": ["string", "null"] if nullable else "string", **extra}
    if description:
        out["description"] = description
    return out


def _opt(schema: dict[str, Any]) -> dict[str, Any]:
    """Campo que puede quedar vacío ("" o null) cuando el dato es desconocido."""
    return {"anyOf": [schema, {"type": "null"}, {"const": ""}], **({"description": schema["description"]} if "description" in schema else {})}


def _values_strategy(scope: str) -> dict[str, Any]:
    return {
        "enum": list(VALUES_STRATEGIES),
        "description": (
            f"Cómo se combinan los values en {scope}: merge (deep-merge, por defecto) o "
            "replace (el override reemplaza el árbol de los defaults del chart). "
            "Con replace, las claves hermanas omitidas se pierden: K8S-VAL-001."
        ),
    }


def _status(scope: str) -> dict[str, Any]:
    return {
        "enum": list(STATUSES),
        "description": (
            f"Ciclo de vida de {scope} (opcional, por defecto active): template (plantilla para clonar), "
            f"draft (borrador; LIFE-001 avisa pasados {DRAFT_MAX_DAYS} días), active, canary o deprecated."
        ),
    }


def _replace_keys(scope: str) -> dict[str, Any]:
    return {
        "type": "array",
        "items": _str(nullable=False, minLength=1),
        "description": (
            f"Bloques de {scope} que se reemplazan enteros aunque la estrategia sea merge "
            "(ruta con puntos, p.ej. customValues o ingress.hosts)."
        ),
    }


def _defs() -> dict[str, Any]:
    return {
        "name": _str(nullable=False, pattern=NAME_PATTERN),
        "ip": _str("IPv4/IPv6, con o sin prefijo (10.0.0.5 o 10.0.0.5/24).", nullable=False, pattern=IP_PATTERN),
        "cidr": _str("Red en notación CIDR (10.0.0.0/24).", nullable=False, pattern=r"^[0-9A-Fa-f:.]+/[0-9]{1,3}$"),
        "vlan": {"type": "integer", "minimum": 1, "maximum": 4094, "description": "VLAN 802.1Q (1-4094)."},
        "ref": _str("`nombre` (mismo sitio) o `sitio/nombre`.", nullable=False, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)?$"),
        "rule_overrides": {
            "type": "array",
            "description": "Cambia la severidad de una regla en este alcance. Sin reason no aplica (RULE-OVR-001).",
            "items": {
                "type": "object",
                "required": ["id", "severity", "reason"],
                "properties": {
                    "id": _str("Id de regla, p.ej. K8S-CP-001 (ver docs/rules.md).", nullable=False),
                    "severity": {"enum": list(OVERRIDE_SEVERITIES)},
                    "reason": _str("Por qué se acepta la desviación (obligatorio).", nullable=False, minLength=1),
                },
            },
        },
    }


def _device_schema() -> dict[str, Any]:
    peer = {
        "type": "object",
        "required": ["device"],
        "description": "Extremo remoto. device debe existir en el sitio (o en `site`); si no, INV-REF-001.",
        "properties": {
            "device": {"$ref": "#/$defs/ref"},
            "site": {"$ref": "#/$defs/name"},
            "port": _str("Puerto del peer (Ethernet1/1, PortChannel10, br-x)."),
        },
    }
    interface = {
        "type": "object",
        "description": "Interfaz lógica o física. Genera una arista si tiene connected_to.",
        "anyOf": [{"required": ["interface"]}, {"required": ["name"]}],
        "properties": {
            "interface": _str("Nombre de la interfaz (eth0, Management0, VLAN_X)."),
            "name": _str("Alias de interface."),
            "parent": _str("Bond o interfaz física que la transporta."),
            "vlan": _opt({"$ref": "#/$defs/vlan"}),
            "ip": _opt({"$ref": "#/$defs/ip"}),
            "gateway": _opt({"$ref": "#/$defs/ip"}),
            "mac": _opt(_str(pattern=r"^[0-9A-Fa-f]{2}([:-][0-9A-Fa-f]{2}){5}$")),
            "mtu": {"type": "integer", "minimum": 576},
            "network": _str("Nombre de subred de la topología."),
            "vrf": _str(),
            "connected_to": peer,
        },
    }
    bond = {
        "type": "object",
        "required": ["name"],
        "description": "Bond/LAG. leaf_pc genera una arista por switch (panel Conexión).",
        "properties": {
            "name": _str(),
            "mode": _str("lacp, active-backup, ..."),
            "members": {"type": "array", "items": {"type": "string"}},
            "leaf_pc": {
                "type": "object",
                "description": "{SWITCH: puerto} en cada switch del par.",
                "additionalProperties": {"type": ["string", "integer", "null"]},
            },
            "allowed_vlans": {"type": "array", "items": {"$ref": "#/$defs/vlan"}},
            "extra_host_vlans": {"type": "array", "items": {"$ref": "#/$defs/vlan"}},
            "mtu": {"type": "integer", "minimum": 576},
        },
    }
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/device",
        "title": "Dispositivo: sites/<sitio>/devices/<tipo>/<HOSTNAME>.yaml",
        "description": "Un archivo por dispositivo. <tipo> (baremetal, network, virtual-machines, ...) es la carpeta y agrupa el grafo.",
        "type": "object",
        "required": ["hostname", "role"],
        "properties": {
            "hostname": _str("Clave del dispositivo en el sitio; igual al nombre del archivo.", nullable=False, pattern=HOSTNAME_PATTERN),
            "role": _str("Rol funcional (spine, server-leaf, mgmt, worker, control-plane, storage, ...).", nullable=False, minLength=1),
            "kind": _str("baremetal, network, vm, ... (informativo; el grafo usa la carpeta)."),
            "vendor": _opt(_str()),
            "model": _opt(_str()),
            "hw_model": _opt(_str()),
            "os": _opt(_str()),
            "serial": _opt(_str()),
            "k8s_roles": {"type": "array", "items": {"type": "string"}},
            "cluster_ref": {
                "description": "Clúster al que pertenece: nombre, sitio/nombre o {name, site}. null/vacío: sin clúster.",
                "anyOf": [
                    {"$ref": "#/$defs/ref"},
                    {"type": "null"},
                    {"const": ""},
                    {
                        "type": "object",
                        "anyOf": [{"required": ["name"]}, {"required": ["ref"]}],
                        "properties": {"name": _str(), "ref": _str(), "site": {"$ref": "#/$defs/name"}},
                    },
                ],
            },
            "pair": _str("Hostname del otro switch del par MLAG/ESI."),
            "leaf_pair": _str("Id del par de leafs (agrupa el grafo)."),
            "networking": {"type": "array", "items": interface},
            "bonds": {"type": "array", "items": bond},
            "oob": {
                "type": "object",
                "description": "Gestión fuera de banda (BMC). switch+port generan una arista hacia el switch MGMT.",
                "properties": {
                    "type": _str(),
                    "ip": _opt({"$ref": "#/$defs/ip"}),
                    "switch": _opt({"$ref": "#/$defs/ref"}),
                    "port": _str(),
                    "vlan": _opt({"$ref": "#/$defs/vlan"}),
                    "undocumented_peer": {"type": "boolean", "description": "true: el switch OOB no está documentado; no se dibuja arista."},
                },
            },
            "hypervisor": {
                "type": "object",
                "description": "Solo VMs: host físico que la ejecuta.",
                "properties": {"device": _opt({"$ref": "#/$defs/ref"}), "cluster": _str(), "namespace": _str()},
            },
            "bgp": {
                "type": "object",
                "properties": {
                    "asn": {"type": ["integer", "string", "null"]},
                    "router_id": _opt({"$ref": "#/$defs/ip"}),
                },
            },
            "vlans": {"type": "array", "items": {"$ref": "#/$defs/vlan"}},
            "mtu": {"type": "integer", "minimum": 576},
            "rule_overrides": {"$ref": "#/$defs/rule_overrides"},
        },
        "$defs": _defs(),
    }


def _topology_schema() -> dict[str, Any]:
    rule = {
        "type": "object",
        "required": ["id", "attach"],
        "properties": {
            "id": _str(),
            "roles": {"type": "array", "items": {"type": "string"}},
            "attach": {"enum": list(ATTACH_KINDS)},
            "leafs_per_node": {"type": "integer", "minimum": 1},
            "bond": _str(),
            "bond_name": _str(),
            "via": _str(),
            "purpose": _str(),
            "description": _str(),
        },
    }
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/topology",
        "title": "Topología de sitio: sites/<sitio>/topology/index.yaml (y site-templates/<id>/topology/index.yaml)",
        "type": "object",
        "properties": {
            "site": {
                "type": "object",
                "properties": {
                    "id": {"$ref": "#/$defs/name"},
                    "operator": _str(),
                    "description": _str(),
                    "infra_range": _opt({"$ref": "#/$defs/cidr"}),
                    "vlan_range": _opt(_str("Rango de VLANs del sitio, p.ej. \"2000-2099\".")),
                    "dns_servers": {"type": "array", "items": {"$ref": "#/$defs/ip"}},
                    "ntp_servers": {"type": "array", "items": {"$ref": "#/$defs/ip"}},
                    "cloned_from": _str(
                        "Id del sitio o plantilla de origen si este sitio se copió. CLONE-001 busca restos de ese id."
                    ),
                },
            },
            "architecture": {"enum": [ARCH_SPINE_LEAF, ARCH_COLLAPSED, ARCH_CUSTOM]},
            "subnets": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": _str("Clave de la subred (la citan vlans[].subnet, NADs y pools)."),
                        "cidr": _opt({"$ref": "#/$defs/cidr"}),
                        "vlan": _opt({"$ref": "#/$defs/vlan"}),
                        "gateway": _opt({"$ref": "#/$defs/ip"}),
                        "vrrp": _opt({"$ref": "#/$defs/ip"}),
                        "vrrp_ip": _opt({"$ref": "#/$defs/ip"}),
                        "vrf": _opt(_str()),
                        "description": _str(),
                    },
                },
            },
            "vlans": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {
                        "id": {"$ref": "#/$defs/vlan"},
                        "name": _str(),
                        "subnet": _str("name de una subred de esta topología."),
                    },
                },
            },
            "clusters": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {"name": _str(), "kind": _str(), "path": _str()},
                },
            },
            "services": {
                "type": "object",
                "description": "Endpoints canónicos del sitio. Son la referencia de XREF-001 cuando una capa declara syslog/NTP/DNS.",
                "properties": {
                    key: {
                        "type": "array",
                        "items": _str(nullable=False, minLength=1),
                        "description": f"Servidores {key} del sitio (IP o hostname, con puerto opcional).",
                    }
                    for key in SERVICE_KEYS
                },
            },
            "undocumented_peers": {"type": "array"},
            "gaps": {"type": "array", "items": {"type": "string"}, "description": "Huecos en texto libre (se muestran en la ficha del sitio)."},
            "connection_rules": {
                "type": "object",
                "description": "Política de cableado. Solo si las fuentes la documentan; activa INV-CAB-001.",
                "properties": {
                    "architecture": {"enum": [ARCH_SPINE_LEAF, ARCH_COLLAPSED, ARCH_CUSTOM]},
                    "pair_policy": {"enum": list(PAIR_POLICIES)},
                    "ports_per_leaf": {"type": "integer", "minimum": 1},
                    "fabric": {
                        "type": "object",
                        "properties": {
                            key: {"type": "integer", "minimum": 0}
                            for key in ("spines", "leaf_pairs", "unpaired_leafs", "mgmt_switches", "dcgw")
                        },
                    },
                    "pairs": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"id": _str(), "leafs": {"type": "array", "items": {"type": "string"}}},
                        },
                    },
                    "rules": {"type": "array", "items": rule},
                },
            },
            "rule_overrides": {"$ref": "#/$defs/rule_overrides"},
        },
        "$defs": _defs(),
    }


def _cluster_schema() -> dict[str, Any]:
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/cluster",
        "title": "Clúster: sites/<sitio>/clusters/<cluster_name>.yaml",
        "description": "El nombre del archivo debe ser cluster_name: cluster_ref lo resuelve así.",
        "type": "object",
        "required": ["cluster_name", "kind"],
        "properties": {
            "cluster_name": _str(nullable=False, pattern=NAME_PATTERN),
            "kind": _str("kubernetes, ceph, ... (solo kubernetes entra en la vista Kubernetes y en las reglas K8S-*)."),
            "status": _status("este clúster"),
            "template_ref": _opt({"$ref": "#/$defs/ref"}),
            "distro": _str(),
            "version": _str("Versión de Kubernetes (v1.30.4+rke2r1, 1.30, ...)."),
            "kubernetes_version": _str(),
            "pod_cidr": _opt({"$ref": "#/$defs/cidr"}),
            "service_cidr": _opt({"$ref": "#/$defs/cidr"}),
            "nodes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "anyOf": [{"required": ["hostname"]}, {"required": ["name"]}],
                    "properties": {
                        "hostname": _str("Hostname de un device del sitio con cluster_ref a este clúster."),
                        "name": _str(),
                        "roles": {"type": "array", "items": {"type": "string"}},
                        "internal_ip": _opt({"$ref": "#/$defs/ip"}),
                    },
                },
            },
            "hosts": {"type": "array"},
            "hosts_missing": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Nodos conocidos por nombre sin YAML de device todavía (no fallan INV-REF-001).",
            },
            "nads": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "namespace": _str(),
                        "name": _str(),
                        "vlan": {"$ref": "#/$defs/vlan"},
                        "subnet": _str("name de una subred de la topología."),
                    },
                },
            },
            "metallb": {
                "type": "object",
                "properties": {
                    "pools": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": _str(),
                                "subnet": _str(),
                                "addresses": {"type": "array", "items": {"type": "string"}},
                            },
                        },
                    },
                    "vips": {"type": ["array", "object"]},
                },
            },
            "values_overrides": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["release"],
                    "properties": {
                        "release": _str("name de un chart del template."),
                        "values_inline": {},
                        "values_ref": _str(),
                        "values_strategy": _values_strategy("este override"),
                        "replace_keys": _replace_keys("este override"),
                    },
                },
            },
            "artifacts": {
                "type": "array",
                "description": (
                    "Insumos que caducan o se renuevan (certificado, CA, kubeconfig, token, licencia). "
                    "Solo metadatos: el PEM no se versiona (HYG-001)."
                ),
                "items": {
                    "type": "object",
                    "required": ["id", "kind"],
                    "properties": {
                        "id": _str("Id del insumo.", nullable=False, pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$"),
                        "kind": {"enum": list(ARTIFACT_KINDS)},
                        "subject": _str(),
                        "issuer": _str(),
                        "expires_on": _str("Fecha de caducidad YYYY-MM-DD. ART-001 si falta, ya pasó o entra en la ventana."),
                        "renew_before_days": {
                            "type": "integer",
                            "description": "Días de margen antes de expires_on. Por defecto 30.",
                        },
                        "rotation": {"enum": list(ROTATIONS)},
                        "location": _str("Dónde vive en el nodo o el gestor; no es el contenido."),
                        "used_by": {
                            "type": "array",
                            "items": _str(nullable=False, minLength=1),
                            "description": "Ids de componentes de deployments/ que lo usan (ART-002).",
                        },
                        "description": _str(),
                    },
                },
            },
            "rule_overrides": {"$ref": "#/$defs/rule_overrides"},
        },
        "$defs": _defs(),
    }


def _template_schema() -> dict[str, Any]:
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/cluster-template",
        "title": "Template: cluster-templates/<nombre>/template.yaml (o sites/<sitio>/cluster-templates/...)",
        "type": "object",
        "required": ["template_name"],
        "properties": {
            "template_name": _str("Igual al nombre de la carpeta; lo citan los clústeres en template_ref.", nullable=False, pattern=NAME_PATTERN),
            "status": _status("este template"),
            "version": _str(),
            "distro": _str(),
            "kubernetes_version": _str(),
            "cni": {"type": "object", "properties": {"primary": _str(), "defaults": {"type": "object"}}},
            "charts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": _str("Nombre del release (único en el template)."),
                        "repo": _str(),
                        "chart": _str(),
                        "version": _str("Fija la versión (K8S-VER-003 si falta)."),
                        "namespace": _str(),
                        "order": {"type": ["integer", "number"]},
                        "depends_on": {"type": "array", "items": {"type": "string"}},
                        "values_ref": _str("Ruta relativa a la carpeta del template (values/<archivo>.yaml)."),
                        "values_inline": {},
                        "values_strategy": _values_strategy("los overrides de este chart"),
                        "replace_keys": _replace_keys("los overrides de este chart"),
                    },
                },
            },
            "rule_overrides": {"$ref": "#/$defs/rule_overrides"},
        },
        "$defs": _defs(),
    }


def _sites_schema() -> dict[str, Any]:
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/sites",
        "title": "Catálogo: sites.yaml",
        "type": "object",
        "properties": {
            "sites": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {
                        "id": _str("Id corto en minúsculas; carpeta sites/<id>.", nullable=False, pattern=r"^[a-z][a-z0-9-]{1,31}$"),
                        "name": _str(),
                        "path": _str("Por defecto sites/<id>."),
                        "description": _str(),
                    },
                },
            },
            "address_spaces": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "sites"],
                    "properties": {
                        "id": _str(pattern=NAME_PATTERN),
                        "description": _str(),
                        "sites": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                        "match": {
                            "type": "object",
                            "properties": {
                                "subnets": {"type": "array", "items": {"type": "string"}},
                                "vlans": {"type": "array", "items": {"$ref": "#/$defs/vlan"}},
                            },
                        },
                    },
                },
            },
        },
        "$defs": _defs(),
    }


def _layers_schema() -> dict[str, Any]:
    source = {
        "type": "object",
        "required": ["id", "dialect", "path"],
        "description": "Archivo o carpeta de la capa, con su dialecto. Ruta relativa a layers[].path.",
        "properties": {
            "id": _str("Id de la fuente dentro de la capa.", nullable=False, pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$"),
            "dialect": {
                "enum": list(DIALECTS),
                "description": (
                    "k8s (manifiestos), helm-values, ansible-vars (vars.yml, group_vars, inventarios), "
                    "env (clave=valor en .env/.conf) o model (YAML de modelo propio)."
                ),
            },
            "path": _str("Archivo o carpeta, relativo a layers[].path.", nullable=False, minLength=1),
            "site": _str("Sitio del inventario contra el que se cruza (por defecto, el de la capa)."),
            "cluster": _str("Clúster asociado (por defecto, el de la capa)."),
            "description": _str(),
        },
    }
    layer = {
        "type": "object",
        "required": ["id", "path"],
        "description": "Una capa de despliegue guardada en este mismo repositorio de datos.",
        "properties": {
            "id": _str("Id de la capa (infraestructura, operacion, hardening…).", nullable=False, pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$"),
            "path": _str("Carpeta de la capa, relativa a la raíz del repo de datos.", nullable=False, minLength=1),
            "description": _str(),
            "site": _str("Sitio del inventario al que pertenece la capa."),
            "cluster": _str("Clúster al que pertenece la capa."),
            "status": _status("esta capa"),
            "sources": {"type": "array", "items": source},
        },
    }
    observed = {
        "type": "object",
        "required": ["id", "path"],
        "description": (
            "Captura de values vivos (estado observado) asociada a un overlay declarado. "
            f"Sin declararla, también se descubre {OBSERVED_DIR}/<sitio>/<clúster>/<release>.yaml."
        ),
        "properties": {
            "id": _str("Id de la captura.", nullable=False, pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$"),
            "path": _str("Archivo YAML, relativo a la raíz del repo de datos.", nullable=False, minLength=1),
            "site": _str("Sitio del clúster."),
            "cluster": _str("cluster_name del overlay declarado."),
            "release": _str("Release (chart del template); vacío = todos los del template."),
            "description": _str(),
        },
    }
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/layers",
        "title": f"Capas y fuentes externas: {LAYERS_FILE} (opcional, en la raíz del repo de datos)",
        "description": (
            "Declara dónde viven las capas de despliegue de este repositorio y en qué dialecto, "
            "para cruzar sus valores compartidos con el inventario (XREF-001) y comparar el "
            "estado observado con el declarado (DRIFT-OBS-001). ISoT solo las lee."
        ),
        "type": "object",
        "properties": {
            "version": {"const": 1},
            "layers": {"type": "array", "items": layer},
            "observed": {"type": "array", "items": observed},
        },
    }


def _phase_ref(description: str) -> dict[str, Any]:
    """Fase: las canónicas, o cualquier otra que el archivo declare en `phases`."""
    return {
        "anyOf": [{"enum": list(PHASES)}, {"type": "string", "minLength": 1}],
        "description": f"{description} Canónicas: {' | '.join(PHASES)}; otra solo si está declarada en phases.",
    }


def _deployments_schema() -> dict[str, Any]:
    external_input = {
        "type": "object",
        "required": ["id", "kind"],
        "description": (
            "Entrada externa que puede pisar lo que dice el repo: un archivo de versión, "
            "un archivo de alcance o una variable de CI. La precedencia se declara."
        ),
        "properties": {
            "id": _str("Id de la entrada; los componentes la citan en inputs.", nullable=False, pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$"),
            "kind": {
                "enum": list(INPUT_KINDS),
                "description": "file-txt (p.ej. versión en un .txt), file-conf (p.ej. límites de alcance) o ci-var.",
            },
            "path": _str("Archivo de este repo de datos (file-txt / file-conf); DEP-004 si no existe."),
            "name": _str("Nombre de la variable (ci-var)."),
            "precedence": {
                "type": "integer",
                "description": "Orden explícito: el valor mayor pisa al menor. Sin declararlo (o repetido) → DEP-004.",
            },
            "description": _str(),
        },
    }
    component = {
        "type": "object",
        "required": ["id", "tool", "phase"],
        "description": "Componente que se despliega con una herramienta, en una fase y con un dueño.",
        "properties": {
            "id": _str("Id del componente dentro del archivo.", nullable=False, pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$"),
            "tool": {"enum": list(TOOLS), "description": "Con qué se aplica."},
            "owner": {
                "enum": list(OWNERS),
                "description": "Controlador dueño del recurso: quién reconcilia (y revierte un parche manual).",
            },
            "phase": _phase_ref("Fase operativa."),
            "version": _str("Versión del chart/imagen. Vacía o `latest` → DEP-003."),
            "release": _str("Release (charts[].name) del cluster-template del clúster; DEP-001 si no existe."),
            "source": _str("Origen: chart, values, manifiesto o playbook."),
            "namespace": _str(),
            "depends_on": {
                "type": "array",
                "items": _str(nullable=False, minLength=1),
                "description": "Ids de otros componentes (DEP-001 si no existen, DEP-002 si hay ciclo).",
            },
            "inputs": {
                "type": "array",
                "items": _str(nullable=False, minLength=1),
                "description": "Ids de inputs que pisan a este componente.",
            },
            "hosts": {
                "type": "array",
                "items": _str(nullable=False, minLength=1),
                "description": "Hostnames del inventario (los cruza XREF-001).",
            },
            "groups": {"type": "array", "items": _str(nullable=False, minLength=1), "description": "Grupos de inventario."},
            "files": {
                "type": "array",
                "items": _str(nullable=False, minLength=1),
                "description": "YAML u otros archivos de configuración de este repo que alimentan el componente (ART-002 si no existen).",
            },
            "status": _status("este componente"),
            "description": _str(),
        },
    }
    phase = {
        "anyOf": [
            {"type": "string", "minLength": 1},
            {
                "type": "object",
                "required": ["id"],
                "properties": {
                    "id": _phase_ref("Nombre de la fase."),
                    "depends_on": {"type": "array", "items": _str(nullable=False, minLength=1)},
                    "description": _str(),
                },
            },
        ],
        "description": "Fase declarada, con su orden relativo (depends_on).",
    }
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/deployments",
        "title": f"Modelo de despliegue: {DEPLOYMENTS_DIR}/<sitio|clúster>.yaml (opcional)",
        "description": (
            "Declara cómo se despliega lo que el inventario describe: componentes con herramienta, "
            "dueño y versión, entradas externas con precedencia, y fases con dependencias. De aquí "
            "salen el checklist de orden de aplicación y las reglas DEP-001…DEP-004. ISoT solo lo lee."
        ),
        "type": "object",
        "properties": {
            "version": {"const": 1},
            "id": _str("Por defecto, el nombre del archivo.", pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$"),
            "site": _str("Sitio del inventario (DEP-001 si no existe)."),
            "cluster": _str("Clúster del sitio (DEP-001 si no existe)."),
            "status": _status("este despliegue"),
            "description": _str(),
            "inputs": {"type": "array", "items": external_input},
            "phases": {"type": "array", "items": phase},
            "components": {"type": "array", "items": component},
        },
    }


def _source_ref() -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["source", "file"],
        "properties": {
            "source": _str("id de una fuente de _ingest/state.yaml."),
            "file": _str("Ruta del archivo dentro de la fuente.", minLength=1),
            "locator": {"type": ["string", "integer"], "description": "Línea, fila, hoja!celda o sección."},
            "commit": {"type": ["string", "null"]},
            "fields": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "note": {"type": ["string", "integer", "null"]},
        },
    }


def _ingest_schemas() -> dict[str, dict[str, Any]]:
    version = {"const": ingest.FORMAT_VERSION}
    entity = _str("<tipo>:<nombre> o <tipo>:<sitio>/<nombre>.", pattern=ingest.ENTITY_PATTERN)
    state = {
        "$schema": DRAFT,
        "$id": "isot:schemas/ingest-state",
        "title": "_ingest/state.yaml: última revisión procesada de cada fuente",
        "type": "object",
        "required": ["version", "isot_version", "processed_at", "sources"],
        "properties": {
            "version": version,
            "isot_version": _str(minLength=1),
            "processed_at": _str("Fecha ISO (YYYY-MM-DD[THH:MM...]).", pattern=r"^\d{4}-\d{2}-\d{2}"),
            "sources": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "required": ["id", "repo"],
                    "anyOf": [
                        {"required": ["commit"], "properties": {"commit": {"type": "string"}}},
                        {"required": ["files"], "properties": {"files": {"minItems": 1}}},
                    ],
                    "properties": {
                        "id": _str(pattern=ingest.ID_PATTERN),
                        "repo": _str("URL o ruta relativa, sin credenciales.", minLength=1, pattern=r"^(?![a-zA-Z][a-zA-Z0-9+.-]*://[^/@]*@)"),
                        "ref": _str(),
                        "commit": {"anyOf": [_str(pattern=r"^[0-9a-f]{7,64}$"), {"type": "null"}]},
                        "files": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["path", "sha256"],
                                "properties": {"path": _str(minLength=1), "sha256": _str(pattern=ingest.SHA256_PATTERN)},
                            },
                        },
                    },
                },
            },
        },
    }
    gaps = {
        "$schema": DRAFT,
        "$id": "isot:schemas/ingest-gaps",
        "title": "_ingest/gaps.yaml: datos desconocidos y conflictos",
        "type": "object",
        "required": ["version", "gaps"],
        "properties": {
            "version": version,
            "gaps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "entity", "kind", "status", "detail"],
                    "properties": {
                        "id": _str(pattern=ingest.ID_PATTERN),
                        "entity": entity,
                        "field": _str(minLength=1),
                        "kind": {"enum": list(ingest.GAP_KINDS)},
                        "status": {"enum": list(ingest.GAP_STATUSES)},
                        "detail": _str(minLength=1),
                        "sources": {"type": "array", "items": {"$ref": "#/$defs/source_ref"}},
                        "candidates": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["value", "source"],
                                "properties": {"value": {}, "source": {"$ref": "#/$defs/source_ref"}},
                            },
                        },
                        "resolution": _str(minLength=1),
                    },
                    "allOf": [
                        {
                            "if": {"properties": {"kind": {"const": "conflict"}}},
                            "then": {"required": ["candidates"], "properties": {"candidates": {"minItems": 2}}},
                        },
                        {
                            "if": {"properties": {"status": {"const": "resolved"}}},
                            "then": {"required": ["resolution"]},
                        },
                    ],
                },
            },
        },
        "$defs": {"source_ref": _source_ref()},
    }
    provenance = {
        "$schema": DRAFT,
        "$id": "isot:schemas/ingest-provenance",
        "title": "_ingest/provenance.yaml: de dónde sale cada entidad",
        "type": "object",
        "required": ["version", "entities"],
        "properties": {
            "version": version,
            "entities": {
                "type": "object",
                "propertyNames": {"pattern": ingest.ENTITY_PATTERN},
                "additionalProperties": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/source_ref"}},
            },
        },
        "$defs": {"source_ref": _source_ref()},
    }
    return {
        "ingest-state.schema.json": state,
        "ingest-gaps.schema.json": gaps,
        "ingest-provenance.schema.json": provenance,
    }


def _asn_value() -> dict[str, Any]:
    number = {"type": "integer", "minimum": 1, "maximum": 4294967294, "description": "ASN (1..4294967294)."}
    return {
        "anyOf": [
            number,
            {
                "type": "object",
                "required": ["asn"],
                "properties": {
                    "asn": number,
                    "private": {
                        "type": "boolean",
                        "description": "true (por defecto en un rol): FAB-003 si el ASN no es privado (RFC 6996).",
                    },
                },
            },
        ]
    }


def _fabric_schema() -> dict[str, Any]:
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/fabric",
        "title": f"Fabric opcional: sites/<sitio>/{FABRIC_DIR}/*.yaml",
        "description": (
            "ASN por rol, mapeo VLAN→VNI, peers BGP externos y syslog/NTP del fabric. "
            "Sin la carpeta, el sitio no tiene fabric. FAB-001…FAB-003."
        ),
        "type": "object",
        "properties": {
            "version": {"const": 1},
            "roles": {
                "type": "object",
                "description": "ASN por rol. private vale true si se omite.",
                "properties": {role: _asn_value() for role in ROLES},
            },
            "vxlan": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["vlan", "vni"],
                    "properties": {
                        "vlan": {"$ref": "#/$defs/vlan"},
                        "vni": {"type": "integer", "minimum": 1, "description": "VNI. FAB-001 si se repite."},
                        "name": _str(),
                    },
                },
            },
            "peers": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name", "remote_asn", "peer_ip"],
                    "properties": {
                        "name": _str(nullable=False, minLength=1),
                        "remote_asn": {"type": "integer", "minimum": 1, "maximum": 4294967294},
                        "peer_ip": {"$ref": "#/$defs/ip"},
                        "local_ip": _opt({"$ref": "#/$defs/ip"}),
                        "private": {
                            "type": "boolean",
                            "description": "Solo si es true se exige que remote_asn sea privado (FAB-003).",
                        },
                        "description": _str(),
                    },
                },
            },
            "syslog": {"type": "array", "items": _str(nullable=False, minLength=1)},
            "ntp": {"type": "array", "items": _str(nullable=False, minLength=1)},
        },
        "$defs": _defs(),
    }


def _hardening_schema() -> dict[str, Any]:
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/hardening",
        "title": f"Vars de hardening: sites/<sitio>/{HARDENING_DIR}/vars.yaml (opcional, sin secretos)",
        "description": (
            "Usuarios permitidos, políticas y flags de syslog/NTP. No pongas contraseñas, "
            "tokens ni claves: ING-SEC-001 y el sentido común. HARD-001 compara syslog y NTP "
            "con topology.services."
        ),
        "type": "object",
        "properties": {
            "version": {"const": 1},
            "mode": {"enum": list(MODES), "description": "audit (solo informa) o remediate (aplica)."},
            "skip_tags": {"type": "array", "items": _str(nullable=False, minLength=1)},
            "users": {
                "type": "array",
                "items": {
                    "anyOf": [
                        _str(nullable=False, minLength=1),
                        {
                            "type": "object",
                            "required": ["name"],
                            "properties": {
                                "name": _str(nullable=False, minLength=1),
                                "groups": {"type": "array", "items": _str(nullable=False, minLength=1)},
                            },
                        },
                    ]
                },
            },
            "policies": {
                "type": "array",
                "items": {
                    "anyOf": [
                        _str(nullable=False, minLength=1),
                        {
                            "type": "object",
                            "required": ["id"],
                            "properties": {
                                "id": _str(nullable=False, minLength=1),
                                "enabled": {"type": "boolean"},
                                "description": _str(),
                            },
                        },
                    ]
                },
            },
            "syslog": {
                "anyOf": [
                    {"type": "array", "items": _str(nullable=False, minLength=1)},
                    {
                        "type": "object",
                        "properties": {
                            "enabled": {"type": "boolean"},
                            "servers": {"type": "array", "items": _str(nullable=False, minLength=1)},
                        },
                    },
                ]
            },
            "ntp": {
                "anyOf": [
                    {"type": "array", "items": _str(nullable=False, minLength=1)},
                    {
                        "type": "object",
                        "properties": {
                            "enabled": {"type": "boolean"},
                            "servers": {"type": "array", "items": _str(nullable=False, minLength=1)},
                        },
                    },
                ]
            },
        },
    }


def _evidence_schema() -> dict[str, Any]:
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/evidence",
        "title": f"Punteros de evidencia: {EVIDENCE_DIR}/index.yaml (opcional)",
        "description": (
            "Asocia una corrida con el commit del repo de datos, la fecha, la herramienta y "
            "la URL o ruta externa del reporte. El reporte no se guarda en git (HYG-001, EVI-001)."
        ),
        "type": "object",
        "properties": {
            "version": {"const": 1},
            "runs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "date", "tool", "report", "result"],
                    "properties": {
                        "id": _str(nullable=False, minLength=1),
                        "commit": _str("SHA del repo de datos (7-64 hex) o local.", pattern=r"^(local|[0-9a-f]{7,64})$"),
                        "date": _str("Fecha ISO (YYYY-MM-DD).", nullable=False, pattern=r"^\d{4}-\d{2}-\d{2}"),
                        "tool": _str("Herramienta que produjo la corrida.", nullable=False, minLength=1),
                        "report": _str("URL (https://…) o ruta externa al reporte. No un archivo de este repo.", nullable=False, minLength=1),
                        "result": {"enum": list(RESULTS)},
                        "site": _str(),
                        "note": _str(),
                    },
                },
            },
        },
    }


def _procedures_schema() -> dict[str, Any]:
    step = {
        "type": "object",
        "required": ["id", "title"],
        "properties": {
            "id": _str(nullable=False, minLength=1),
            "title": _str(nullable=False, minLength=1),
            "phase": _str("Fase (canónica o declarada en el deployment)."),
            "components": {
                "type": "array",
                "items": _str(nullable=False, minLength=1),
                "description": "Ids de componentes de deployments/. PROC-001 si no existen.",
            },
            "prechecks": {"type": "array", "items": _str(nullable=False, minLength=1)},
            "postchecks": {"type": "array", "items": _str(nullable=False, minLength=1)},
        },
    }
    return {
        "$schema": DRAFT,
        "$id": "isot:schemas/procedures",
        "title": f"Procedimiento: {PROCEDURES_DIR}/*.yaml (opcional)",
        "description": "Pasos, fase y verificaciones enlazados a componentes del modelo de despliegue.",
        "type": "object",
        "properties": {
            "version": {"const": 1},
            "id": _str("Por defecto, el nombre del archivo."),
            "site": _str(),
            "cluster": _str(),
            "phase": _str(),
            "deployment": _str("Id de deployments/<id>.yaml. PROC-001 si no existe."),
            "steps": {"type": "array", "minItems": 1, "items": step},
            "rollback": _str("Cómo deshacer la corrida, en texto."),
        },
    }


def build_schemas() -> dict[str, dict[str, Any]]:
    out = {
        "sites.schema.json": _sites_schema(),
        "topology.schema.json": _topology_schema(),
        "device.schema.json": _device_schema(),
        "cluster.schema.json": _cluster_schema(),
        "cluster-template.schema.json": _template_schema(),
        "layers.schema.json": _layers_schema(),
        "deployments.schema.json": _deployments_schema(),
        "fabric.schema.json": _fabric_schema(),
        "hardening.schema.json": _hardening_schema(),
        "evidence.schema.json": _evidence_schema(),
        "procedures.schema.json": _procedures_schema(),
    }
    out.update(_ingest_schemas())
    from isot.render_schemas import render_schemas

    out.update(render_schemas())
    return out


def render(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def schema_dir() -> Path:
    return tool_root() / SCHEMA_DIR


def write_schemas(directory: Path | None = None) -> list[Path]:
    directory = directory or schema_dir()
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, schema in build_schemas().items():
        path = directory / name
        path.write_text(render(schema), encoding="utf-8")
        written.append(path)
    return written


def check_schemas(directory: Path | None = None) -> list[str]:
    directory = directory or schema_dir()
    problems = []
    expected = build_schemas()
    for name, schema in expected.items():
        path = directory / name
        if not path.is_file() or path.read_text(encoding="utf-8") != render(schema):
            problems.append(f"{SCHEMA_DIR}/{name} no está al día. Ejecuta: python -m isot.schemas --write")
    for path in sorted(directory.glob("*.schema.json")) if directory.is_dir() else []:
        if path.name not in expected:
            problems.append(f"{SCHEMA_DIR}/{path.name} sobra (no lo genera isot.schemas)")
    return problems


def repo_documents(repo: Path) -> Iterator[tuple[str, Path]]:
    """(schema, archivo) de cada YAML del repo de datos que ISoT carga."""
    if (repo / "sites.yaml").is_file():
        yield "sites.schema.json", repo / "sites.yaml"
    sites, _ = load_catalog(repo)
    for site in sites:
        if site.topology_path.is_file():
            yield "topology.schema.json", site.topology_path
        for path in iter_yaml_files(site.devices_dir):
            yield "device.schema.json", path
        for path in iter_yaml_files(site.clusters_dir):
            yield "cluster.schema.json", path
        for path in iter_template_files(site.templates_dir):
            yield "cluster-template.schema.json", path
    for path in iter_template_files(repo / "cluster-templates"):
        yield "cluster-template.schema.json", path
    site_templates = repo / "site-templates"
    if site_templates.is_dir():
        for child in sorted(site_templates.iterdir()):
            topo = child / "topology" / "index.yaml"
            if topo.is_file():
                yield "topology.schema.json", topo
    if (repo / LAYERS_FILE).is_file():
        yield "layers.schema.json", repo / LAYERS_FILE
    deployments = repo / DEPLOYMENTS_DIR
    if deployments.is_dir():
        for child in sorted(deployments.iterdir()):
            if child.is_file() and not child.is_symlink() and child.suffix.lower() in {".yaml", ".yml"}:
                yield "deployments.schema.json", child
    for site in sites:
        fabric = repo / site.rel_path / FABRIC_DIR
        if fabric.is_dir():
            for path in sorted(fabric.rglob("*")):
                if path.is_file() and not path.is_symlink() and path.suffix.lower() in {".yaml", ".yml"} and not path.name.startswith("_"):
                    yield "fabric.schema.json", path
        for name in VARS_NAMES:
            hardening = repo / site.rel_path / HARDENING_DIR / name
            if hardening.is_file() and not hardening.is_symlink():
                yield "hardening.schema.json", hardening
                break
    evidence = repo / EVIDENCE_DIR
    for name in ("index.yaml", "index.yml"):
        path = evidence / name
        if path.is_file() and not path.is_symlink():
            yield "evidence.schema.json", path
            break
    procedures = repo / PROCEDURES_DIR
    if procedures.is_dir():
        for path in sorted(procedures.rglob("*")):
            if path.is_file() and not path.is_symlink() and path.suffix.lower() in {".yaml", ".yml"} and not path.name.startswith("_"):
                yield "procedures.schema.json", path
    if (repo / "renders.yaml").is_file():
        yield "renders.schema.json", repo / "renders.yaml"
    manifests = repo / "manifest-templates"
    if manifests.is_dir():
        for child in sorted(manifests.iterdir()):
            if (child / "template.yaml").is_file():
                yield "render-template.schema.json", child / "template.yaml"
    for name in (ingest.STATE_FILE, ingest.GAPS_FILE, ingest.PROVENANCE_FILE):
        path = repo / ingest.INGEST_DIR / name
        if path.is_file():
            yield f"ingest-{name.removesuffix('.yaml')}.schema.json", path


class SchemasUnavailable(RuntimeError):
    pass


def _validator(schema: dict[str, Any]):
    try:
        import jsonschema
    except ImportError as exc:  # pragma: no cover - depende del entorno
        raise SchemasUnavailable("falta jsonschema: pip install 'isot[schemas]' (o pip install jsonschema)") from exc
    return jsonschema.Draft202012Validator(schema)


def validate_document(schema_name: str, data: Any) -> list[str]:
    validator = _validator(build_schemas()[schema_name])
    out = []
    for error in sorted(validator.iter_errors(ingest.jsonable(data)), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(part) for part in error.absolute_path) or "(raíz)"
        out.append(f"{where}: {error.message}")
    return out


def schema_issues(repo: Path) -> list[tuple[str, str]]:
    """[(ruta relativa, mensaje)] de los YAML que no cumplen su schema."""
    issues: list[tuple[str, str]] = []
    for name, path in repo_documents(repo):
        rel = path.relative_to(repo).as_posix()
        try:
            data = load_yaml(path)
        except Exception as exc:  # YAML inválido: ya lo reporta el validador/cargador
            issues.append((rel, f"YAML inválido: {str(exc).splitlines()[0]}"))
            continue
        for message in validate_document(name, data):
            issues.append((rel, f"{rel} ({name}): {message}"))
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m isot.schemas", description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="Regenera schemas/*.schema.json.")
    group.add_argument("--check", action="store_true", help="Falla si schemas/ no está al día.")
    group.add_argument("--repo", help="Valida un repositorio de datos contra los schemas.")
    args = parser.parse_args(argv)
    if args.write:
        for path in write_schemas():
            print(f"escrito {SCHEMA_DIR}/{path.name}")
        return 0
    if args.check:
        problems = check_schemas()
        for line in problems:
            print(line, file=sys.stderr)
        if not problems:
            print("schemas/ al día")
        return 1 if problems else 0
    try:
        issues = schema_issues(Path(args.repo))
    except SchemasUnavailable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for _, message in issues:
        print(f"[ERROR] {message}")
    if not issues:
        print("Schemas: OK")
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
