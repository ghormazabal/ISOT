# Orden de aplicación — core1/core1-platform

Generado por ISoT desde `deployments/`. No editar a mano: edita el modelo.

## Modelo `core1-platform` — clúster `core1-platform`

Archivo: `deployments/core1-platform.yaml` · status: active

Despliegue de la plataforma: ansible, helm, gitops y kubectl.

### 1. Fase `bootstrap`

| # | componente | herramienta | versión | dueño | depende de |
|---|---|---|---|---|---|
| 1 | `baseline` | ansible | — | ansible | — |

### 2. Fase `day-1`

| # | componente | herramienta | versión | dueño | depende de |
|---|---|---|---|---|---|
| 1 | `bundle` | gitops | 1.2.0 | gitops | baseline |
| 2 | `metallb` | helm | 0.14.9 | fleet | baseline |
| 3 | `registries` | kubectl | — | kubectl | baseline |

### 3. Fase `day-2`

| # | componente | herramienta | versión | dueño | depende de |
|---|---|---|---|---|---|
| 1 | `platform-chart` | helm | 1.2.0 | helm | metallb, registries |

### 4. Fase `cutover`

| # | componente | herramienta | versión | dueño | depende de |
|---|---|---|---|---|---|
| 1 | `handoff` | kubectl | — | kubectl | platform-chart, bundle |

### Entradas externas (de menor a mayor precedencia)

La última de la lista pisa a las anteriores.

| orden | entrada | tipo | origen |
|---|---|---|---|
| 1 | `versions` | file-txt | deployments/inputs/chart-versions.txt |
| 2 | `scope` | file-conf | deployments/inputs/scope.conf |
| 3 | `image-tag` | ci-var | IMAGE_TAG |
