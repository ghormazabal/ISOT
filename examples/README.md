# Ejemplos ficticios

Datos de laboratorio (RFC 1918, TEST-NET, `example.invalid`). No son un
inventario real.

| Carpeta | Qué es |
| --- | --- |
| `demo-repo/` | Inventario de `isot demo` (SITE1 y SITE2). |
| `messy-source/` | Ingesta: fuentes desordenadas → `expected-repo/`. Ver su README. |
| `three-layer-repo/` | Tres capas de un solo sitio (`lab1`). Ver su README. |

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
