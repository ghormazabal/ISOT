# Ejemplos ficticios

Datos de laboratorio (RFC 1918, TEST-NET, `example.invalid`). No son un
inventario real.

| Carpeta | Qué es |
| --- | --- |
| `demo-repo/` | Inventario de `isot demo` (SITE1 y SITE2). |
| `messy-source/` | Ingesta: fuentes desordenadas → `expected-repo/`. Ver su README. |
| `three-layer-repo/` | Tres capas de un solo sitio (`lab1`). Ver su README. |
| `showcase-repo/` | Dos sitios (`core1`, `edge2`) que cubren capas, fabric, despliegue, insumos que caducan, YAML de cada componente, renders y ciclo de vida. Ver su README. |

## Abrir las tres capas

Desde la raíz de ISoT:

```bash
isot web --repo examples/three-layer-repo
```

Con Docker Compose, el mismo puerto local que el resto de la herramienta:

```bash
ISOT_DATA_REPO=./examples/three-layer-repo docker compose up
```

O un `isot.yaml` (no se versiona) apuntando al ejemplo. Dentro del repo de
datos, `examples/three-layer-repo/isot.example.yaml` usa `path: .`. Desde la
raíz de ISoT:

```yaml
version: 1
data_repo:
  path: examples/three-layer-repo
edit:
  enabled: false
```

```bash
isot web --config isot.yaml
```

`python -m isot.validator --repo examples/three-layer-repo` sale **0**. Los
avisos (syslog desfasado, overlay `replace`, captura observada, grupo
heredado) están dejados a propósito; el detalle está en el README de esa
carpeta. No forma parte del CI como paso que deba pasar en silencio: lo
cubre `tests/test_three_layer.py`.

## Abrir el showcase

Dos sitios ficticios con el resto del modelo (fabric, capas, despliegue,
insumos que caducan, YAML de cada componente, renders, hardening,
evidencias, procedimientos e ingesta):

```bash
isot web --repo examples/showcase-repo
```

```bash
ISOT_DATA_REPO=./examples/showcase-repo docker compose up
```

`python -m isot.validator --repo examples/showcase-repo --schemas` sale **0**.
`isot drift` sale **1**: la captura de `apps` trae `replicas: 3` y el overlay
declara `1` (`DRIFT-OBS-001`). No hay archivos `drifted`. Los huecos abiertos
salen como `ING-GAP-001`. El detalle está en el README de esa carpeta. El CI
valida schemas e índices; los avisos los cubre `tests/test_showcase.py`.
