# Showcase: dos sitios ficticios

Repositorio de datos de ejemplo. Cubre el modelo de ISoT con dos sitios
genéricos (`*.example.invalid`, RFC 1918, TEST-NET, ASN privados). No es un
inventario real.

## Sitios

**core1** es el sitio principal: spine-leaf (2 spines, 2 pares de leaf),
clúster de plataforma con control plane de 3 nodos y MetalLB en BGP,
clúster de aplicaciones con control plane externo (`apps-hosted`),
almacenamiento en un clúster aparte y hardening en `mode: remediate`.

**edge2** se clonó de core1 (`cloned_from` en la topología y en
`sites/edge2/clone.yaml`) y ya está limpio: hostnames, grupos e IPs propios.
El fabric es más chico (1 spine, 1 par de leaf). El clúster `edge2-edge`
también tiene el control plane fuera del sitio y anuncia MetalLB en L2.
Hardening en `mode: audit`.

Los dos DCGW comparten la IP `10.255.0.1` dentro del address space `dci`.
Es anycast documentado: `INV-IP-001` está en `severity: off` en las dos
topologías, con el motivo en `rule_overrides`.

## Aspecto de ISoT → dónde verlo

| Aspecto | Dónde |
| --- | --- |
| Catálogo y address space | `sites.yaml` (`dci`, subred `DCI` en los dos sitios) |
| Topología, services, cableado, huecos | `sites/<sitio>/topology/index.yaml` |
| Devices (baremetal, red, VM), OOB, bonds, DCI | `sites/<sitio>/devices/` |
| Clon limpio | `sites/edge2/clone.yaml` y `topology.site.cloned_from` |
| Fabric ASN / VXLAN / peers TEST-NET | `sites/<sitio>/fabric/index.yaml` |
| Cluster-templates y values | `cluster-templates/` |
| Clústeres, NADs, MetalLB, registries, status | `sites/<sitio>/clusters/` |
| `values_strategy: merge` | chart `platform` y el override de `core1-platform` |
| `values_strategy: replace` | override del release `apps` en `core1-apps` (repite las claves hermanas) |
| `replace_keys` | override del release `gateway` (repite `ingress`, `hosts` y `replicas`) |
| `resource-policy: keep` habilitado | `persistence` del release `apps` y el ConfigMap de `layers/operacion/manifests/` |
| Capas (k8s, helm-values, ansible-vars, env, model) | `layers.yaml` y `layers/` |
| Captura observada | `observed/core1/core1-apps/apps.yaml` |
| Despliegue (ansible, helm, gitops, kubectl) | `deployments/` |
| Renders | `renders.yaml` y `rendered/` (generados por el motor) |
| Hardening | `sites/<sitio>/hardening/vars.yaml` |
| Evidencias (solo punteros) | `evidence/index.yaml` |
| Procedimientos | `procedures/` |
| Ingesta | `_ingest/` |
| Ciclo de vida | `active` plataforma, `canary` apps, `draft` edge, `template` en `edge-hosted` (sí referenciado), `deprecated` en `retired-notes` y en `core1-storage` (no referenciados) |

## Cómo abrirlo

Desde la raíz de ISoT:

```bash
isot web --repo examples/showcase-repo
```

Con Docker Compose:

```bash
ISOT_DATA_REPO=./examples/showcase-repo docker compose up
```

`isot.example.yaml` de esta carpeta usa `data_repo.path: .` si el cwd es este
repo. `isot.multi.example.yaml` abre este repo y `examples/demo-repo` a la vez
(`repos:`). ISoT no acepta `data_repo` y `repos` en el mismo archivo: copia
uno de los dos a `isot.yaml` (ese archivo no se versiona).

## Avisos dejados a propósito

`python -m isot.validator --repo examples/showcase-repo --schemas` termina en
**0**. No hay errores.

| Qué | Dónde |
| --- | --- |
| `DRIFT-OBS-001` | La captura de `apps` trae `customValues.replicas: 3` y el overlay declara `1`. `isot drift` sale **1** por esa diferencia. Ningún archivo de `rendered/` está `drifted`: los que genera un render quedan `managed`. Los archivos de `layers/` quedan `manual` (no los genera un render). |
| `ING-GAP-001` | GAP-001 y GAP-004 abiertos (info). GAP-002 es un conflicto `needs-human` (aviso). GAP-003 está resuelto y no se muestra. |

El anycast `10.255.0.1` no aparece como error: el override de `INV-IP-001` lo documenta.
