# Fuentes de este ejemplo

Notas ficticias en `_ingest/sources/` (hosts, fabric, catálogo de charts).
No hay planillas ni configs de un fabricante: el ejemplo se armó para cubrir
el modelo de ISoT con datos genéricos.

| Fuente | Archivo | Qué aporta |
| --- | --- | --- |
| lab-notes | hosts.md | sitios, hosts, IPs, huecos, DCI |
| lab-notes | fabric.md | ASN, peers TEST-NET, MetalLB, hardening |
| lab-notes | cluster-templates.md | charts, estrategias de values, registries |

Normalización: hostnames en minúsculas, IPs con el prefijo de su subred,
interfaces ya en forma larga (`Ethernet`, `GigabitEthernet`, `PortChannel`).
