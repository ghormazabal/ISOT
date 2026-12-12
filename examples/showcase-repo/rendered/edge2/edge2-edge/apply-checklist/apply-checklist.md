# Orden de aplicación — edge2/edge2-edge

Generado por ISoT desde `deployments/`. No editar a mano: edita el modelo.

## Modelo `edge2-edge` — clúster `edge2-edge`

Archivo: `deployments/edge2-edge.yaml` · status: draft

Despliegue borrador del clúster edge.

### 1. Fase `bootstrap`

| # | componente | herramienta | versión | dueño | depende de |
|---|---|---|---|---|---|
| 1 | `baseline` | ansible | — | ansible | — |

### 2. Fase `day-1`

| # | componente | herramienta | versión | dueño | depende de |
|---|---|---|---|---|---|
| 1 | `edge-chart` | helm | 0.9.1 | helm | baseline |

### 3. Fase `day-2`

| # | componente | herramienta | versión | dueño | depende de |
|---|---|---|---|---|---|
| 1 | `namespaces` | kubectl | — | kubectl | edge-chart |

### 4. Fase `cutover`

| # | componente | herramienta | versión | dueño | depende de |
|---|---|---|---|---|---|
| 1 | `accept` | kubectl | — | kubectl | namespaces |

### Entradas externas (de menor a mayor precedencia)

La última de la lista pisa a las anteriores.

| orden | entrada | tipo | origen |
|---|---|---|---|
| 1 | `versions` | file-txt | deployments/inputs/chart-versions.txt |
| 2 | `scope` | file-conf | deployments/inputs/scope.conf |
| 3 | `image-tag` | ci-var | IMAGE_TAG |
