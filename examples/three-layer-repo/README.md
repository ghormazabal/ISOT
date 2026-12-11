# Tres capas: sitio lab1

Ejemplo ficticio de un repo de datos con inventario canónico y tres capas en
el mismo repositorio. Nada de esto es un sitio real.

```
sites/lab1/                  inventario (topología, devices, clúster, fabric, hardening)
layers/infraestructura/      modelos de fabric y registries
layers/operacion/            manifiesto, overlay y playbook
layers/hardening/            vars, inventarios bm/vms, group_aliases, versión
observed/                    captura de values vivos
deployments/                 cómo se aplica
procedures/                  pasos enlazados al deployment
evidence/index.yaml          puntero a un reporte externo (el HTML no está en git)
```

## Cómo verlo

Desde la raíz de ISoT:

```bash
isot web --repo examples/three-layer-repo
```

Docker Compose (solo `127.0.0.1`, igual que el resto):

```bash
ISOT_DATA_REPO=./examples/three-layer-repo docker compose up
```

`isot.example.yaml` de esta carpeta sirve si arrancas con el cwd aquí
(`data_repo.path: .`).

## Hallazgos dejados a propósito

`python -m isot.validator --repo examples/three-layer-repo` termina en **0**.
No hay errores. Los avisos son estos:

| Qué | Dónde se ve |
| --- | --- |
| Syslog `10.0.8.99` en la capa de infraestructura, distinto de `topology.services` (`10.0.8.10`) | `XREF-001` |
| `layers/operacion/manifests/metallb-pools.yaml` no lo genera ningún render | deriva `manual` (`isot drift` o `GET /api/renders/drift`) |
| El override `customValues` reemplaza el bloque y omite `ingress` y `hosts` | `K8S-VAL-001` |
| La captura observada tiene `replicas: 3` y el overlay `1` | `DRIFT-OBS-001` |
| El grupo `edge1_bm` quedó del origen `edge1` | `CLONE-001` |

La campana de hallazgos de la UI lista los cuatro avisos. La deriva `manual`
está en Renders → deriva (`/api/renders/drift`), no es una regla.

El fabric del sitio (`sites/lab1/fabric/`) sí coincide con la topología: el
desfase vive solo en la capa. `sites/lab1/hardening/vars.yaml` también
coincide, así que `HARD-001` no sale.
