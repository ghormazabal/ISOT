# Instrucciones para agentes de IA (ISoT): herramienta y edición de datos

Alcance de este archivo:

- **§1-9**: navegar y editar un repositorio de datos que **ya existe**.
- **§10**: desarrollo de la herramienta.

Para **construir o actualizar** un repositorio de datos a partir de fuentes
desordenadas (planillas, CSV, notas, configs), la guía es
[docs/llm/INGEST.md](docs/llm/INGEST.md): formato esperado, procedimiento,
convenciones de `_ingest/` y prompt. Para **templates de render**
(`manifest-templates/`, `renders.yaml`: Netplan, manifiestos…) la guía es
[docs/llm/RENDERS.md](docs/llm/RENDERS.md) (para personas:
[docs/renders/GUIDE.md](docs/renders/GUIDE.md)). Índice de guías: [AGENTS.md](AGENTS.md).

Límite: el repo de ISoT solo trae templates de render genéricos
(`templates/manifests/`, solo lectura) y ejemplos; los templates de un
cliente y toda salida renderizada van al repo de datos, nunca dentro de ISoT.
Los renders funcionan enteramente dentro del mismo repo de datos (carpeta
`rendered/` o el `target_dir` de la instancia, commit en una rama `wizard/…`
de ese repo): ISoT nunca mueve ni escribe nada de un repositorio a otro.

ISoT es un visualizador/editor local: el inventario vive en uno o varios
**repositorios de datos** aparte, clonados por el usuario (lista `repos` en
`isot.yaml`, o `data_repo.path` para uno solo, o `--repo DIR`; ver
`isot config`). Cada repositorio es una fuente de verdad independiente de
varios sitios lógicos, con sus propios permisos y CI: no mezcles sitios ni
referencias entre ellos. La API de datos de cada uno cuelga de
`/api/repos/{id}/…`. Este repositorio no contiene inventario; solo ejemplos
ficticios (`examples/demo-repo/`, `examples/messy-source/`).
Todas las rutas de abajo son relativas a la raíz del repositorio de datos. El
estado vive en Git como YAML/JSON. Si un objeto no está en estos archivos,
**no existe**. Los campos vacíos y `topology/index.yaml` → `gaps` /
`undocumented_peers` son huecos reales: no los rellenes.

Los datos de ejemplo están **anonimizados**. No reintroduzcas nombres de
clientes, operadores, FQDN reales ni planes IP originales. El hook
`isot-leakcheck` (hashes, no texto en claro) debe seguir en verde.

## 1. Navegar siempre desde los índices

No parsees todos los YAML de golpe.

1. `sites.yaml` — catálogo de sitios y `address_spaces` compartidos.
2. `sites/_sites_index.json` — conteos y enlaces entre sitios.
3. `sites/<id>/devices/_device_index.json` — hosts de ese sitio.
4. `sites/<id>/clusters/_cluster_index.json`
5. `cluster-templates/_template_index.json` — catálogo global (`used_by` incluye `sitio/clúster`).
6. `sites/<id>/cluster-templates/_template_index.json` — templates solo de ese sitio.

Los JSON índice son **generados**. No los edites a mano.

## 2. Carga perezosa

Abre el YAML de detalle **solo bajo demanda**:

- Host: `path` del índice de dispositivos.
- Clúster: `sites/<id>/clusters/<nombre>.yaml`. Ahí viven `values_overrides`,
  `status` y, si están declarados, `artifacts:` (metadatos de caducidad).
- Deployment del clúster: `deployments/<id>.yaml`. Cada componente puede
  listar `files:` (rutas de este repo).
- Template global: `cluster-templates/<nombre>/template.yaml` (legacy: `<nombre>.yaml` en el primer nivel). Si el repo de datos no lo tiene, se resuelve en las carpetas `templates:` de `isot.yaml` y luego en `templates/cluster-templates/` de ISoT (ruta virtual `@isot/<nombre>/template.yaml`).
- Template de sitio: `sites/<id>/cluster-templates/<nombre>/template.yaml`.
- Values de un chart: **no** están en el YAML del template si usa `values_ref`. Abre `cluster-templates/<nombre>/values/<archivo>.yaml` (o el `values_inline` del chart) **solo al expandir ese release**.
- No indexar ni tratar `values/*.yaml` como templates.

## 3. Cómo resolver referencias

Por defecto el sitio del documento actual. Para cruzar DCs hay que ser explícito.

| Campo | Resolución |
| --- | --- |
| `cluster_ref: nombre` | `sites/<sitio-actual>/clusters/<nombre>.yaml` |
| `cluster_ref: otro/nombre` | `sites/otro/clusters/nombre.yaml` |
| `template_ref: nombre` | primero `sites/<sitio>/cluster-templates/<nombre>/template.yaml`, si no el catálogo global |
| `charts[].values_ref` | ruta relativa a la carpeta del template; si no existe o no es YAML, el validador falla |
| `values_overrides[].release` | debe ser un `charts[].name` del template resuelto |
| `connected_to.device` + `site` | hostname en `sites/<site>/devices/` |
| `connected_to.device` sin `site` | hostname en el sitio actual |
| NAD `vlan` / `subnet` | topology **de ese sitio** |
| MetalLB `subnet` y addresses | CIDR de la topology **de ese sitio** |

Las IPs y VLANs **pueden repetirse entre sitios** (espacios separados). El
validador solo cruza sitios si un `address_space` los lista (p. ej.
`dci-overlay` con la subred `DCI`).

Los nodos de un clúster kubernetes (`nodes[].hostname`) deben existir en el
**mismo sitio** y tener el mismo `cluster_ref`. Los hosts de un clúster Ceph
viven en `hosts[]`; no inventes fichas para equipos que no están ahí.

Hostnames de Kubernetes a veces van en minúsculas (`site1-ctrl001`); el
hostname canónico del dispositivo es el del YAML (`SITE1-CTRL001`). El
campo `k8s_name` guarda el nombre k8s.

## 4. No alucinar inventario

- No inventes hosts, IPs, VLANs, templates ni workloads.
- Hardware sin marca: `vendor: generic`, `model: leaf-32x100g` /
  `mgmt-48x1g` / `compute-2u` / `compute-12x25g`. Switches: `os: nos`.
  OOB: `type: bmc` (no nombres de BMC de fabricante).
- No conviertas el modelo en DCIM físico (racks, U, cables).
- `undocumented_peers` no tienen YAML: menciónalos como ausentes.

## 5. Tras editar YAML

1. `python -m isot.validator --repo <repo de datos>` (sin `--repo` usa `isot.yaml`; `--repo-id ID` o `--all`)
2. `python -m isot.indexer --repo <repo de datos>` (**siempre** tras añadir o
   cambiar archivos; incremental. Commitea los `_*_index.json` y
   `_index_manifest.json` en el mismo commit; `--check` lo verifica y la regla
   IDX-001 avisa si quedó desfasado)
3. `python -m isot.leakcheck` (si tocaste el repo de la herramienta o `examples/`)
4. No hagas commit si alguno falla o si un `_*_index.json` quedó desfasado.
5. Altas por UI: wizard (rama `wizard/…`), no commits directos en main.

## 6. `[AI-Context]`

Comentarios `# [AI-Context]: ...` son contexto semántico. No son campos parseables.

## 7. Kubernetes y sitios

Un clúster k8s referencia opcionalmente un template (`template_ref`). El
template define distro, CNI, node_pools, add-ons y `charts[]` (nombre, repo,
chart, versión, namespace, orden, `depends_on`, values). El clúster aporta
CIDRs, NADs, MetalLB, StorageClasses, nodos y `values_overrides` por release.

Cómo leer charts y values **sin alucinar**:

1. La lista de Helm releases es `charts[]`. Si un chart no está ahí, **no lo
   instala el template**. `apps_live` del clúster es estado observado, no
   catálogo del template: no copies `rancher-logging` / `etcd-defrag` /
   `rke2-traefik` al template porque aparecen en vivo.
2. `version`, `repo` o `namespace` vacíos son **faltantes**. No inventes
   registry, chart name distinto ni versión a partir de `apps_live`.
3. Values del template: `values_ref` (archivo) o `values_inline`. Si ambos
   faltan, los values son desconocidos. No rellenes un árbol Helm “típico”.
4. Values del clúster: solo las claves en `values_overrides` de ese release.
   El resto se **hereda** del template. Por defecto, deep-merge de mapas;
   listas y escalares se sustituyen. Excepción: `values_strategy: replace`
   sustituye el árbol entero, y `replace_keys` (rutas con punto, p.ej.
   `customValues`) sustituye solo ese bloque. La clave puede estar en el
   chart del cluster-template o en el override del clúster; la del clúster
   pesa más (`replace_keys` del override, si la lista no está vacía, sustituye
   a la del chart). Las claves hermanas del default que no se repiten se
   pierden (`K8S-VAL-001`). Si la fuente no declara la estrategia, no la
   inventes: el default es merge. Detalle y snippets:
   [docs/llm/DATA_MODEL.md](docs/llm/DATA_MODEL.md) §4.
   No asumas que `pod_cidr` del clúster es un override Helm si no está en
   `values_overrides`.
5. `others_keys` del template se modelan como charts sin versión ni values.
   No los traduzcas a nombres de chart de Rancher (`logging` ≠
   `rancher-logging`) salvo que el inventario lo declare.

`site1-platform` y `site1-manager` no usan template (`template_ref: null`).
`site1-apps` y `site2-edge` usan el template **global**
`rke2-rancher-hybrid-calico`.

La UI tiene selector de sitio (Todos / SITE1 / SITE2). Vista **Sitios**
(global: DCs y DCI), **Red** (dispositivos de un sitio) y **Kubernetes**
(templates y clústeres; pestañas Grafo / Explorador / Diff values). El modo
**Comparar** (un control en la barra, estado en `?base=&head=`) pide
`/api/refs`, `/api/refs/resolve`, `/api/diff`, `/api/findings?base=&head=`,
`/api/compare/files|file` y `/api/renders/compare` (árboles de git sin
checkout, cacheados por SHA fuera de ISoT). Base y head pueden ser `local`
(working tree con cambios sin commit), rama, tag, SHA (corto) o `HEAD~N`.
Guía: [docs/compare/GUIDE.md](docs/compare/GUIDE.md).
El estado de un hijo se propaga al sitio/clúster/template/release padre
(`inherited`, `child_counts`, `children`). El default es **solo lectura**.

## 8. Wizards (solo con `ISOT_EDIT=1`)

No edites YAML a mano si el usuario pide un alta por UI. Endpoints
`GET /api/wizard/cabling-defaults`, `POST /api/wizard/site/preview|commit` y
`/api/wizard/device/preview|commit`.
**Editar** es un toggle: si ya estás en el wizard, vuelve a Sitios /
Kubernetes / Comparar con el mismo sitio. El avance (wizard, paso, campos,
reglas, preview) vive en el estado de la app y en `sessionStorage`
(`isot.wizard.session`); sobrevive recarga y cambio de pestaña. Badge
**borrador** en el botón; **Descartar borrador** con confirmación. Tras un
commit exitoso el borrador se limpia.
El preview no escribe: devuelve YAML, campos auto y el **grafo propuesto**
(mismo diff semántico que Comparar, overlay en memoria). El commit:

1. crea `wizard/<slug>` desde HEAD
2. escribe YAML + índices
3. corre el validador; si falla, `git reset --hard` y borra la rama
4. hace commit y vuelve a la rama original

Arquitectura y cableado del sitio nuevo (`isot/cabling.py`): el wizard pregunta
Spine-Leaf / collapsed-core / custom y las cantidades (spines, pares de leafs,
MGMT, DCGW, nodos por rol). Las **reglas de conexión** viven en
`sites/<id>/topology/index.yaml` → `connection_rules` (dual-home a 2 leafs del
mismo par con bond LACP, leaf→todos los spines, bondS de storage, OOB al MGMT,
fill-first o round-robin). El generador crea devices, `connected_to`,
PortChannels y bonds a partir de esas reglas. **Agregar device** las respeta
(siguiente par con puertos libres). Sitios existentes sin el bloque: infiere
de los hermanos y ofrece guardarlas. El validador emite `[WARN]` (no error) si
un device las viola.

Autoasignación (`isot/allocator.py`): hostname del **mismo rol y tipo**
(número más bajo libre de ese prefijo). Si no hay hermanos en el clúster,
busca el rol en otros clústeres del sitio; si no existe en el sitio, el
patrón sale de otro sitio o del convenio (apps-worker/worker→NODE,
edge-server/platform-server→CTRL, storage→STOR, leaf→LEAF, spine→SPNE,
mgmt→MGMT, dcgw→DCGW). Nunca reutilices el prefijo de otro rol. Specs
(interfaces, bonds) salen de connection_rules o del device más parecido
del clúster **sin** heredar hostname ni rol; la UI dice
`sin hermanos del mismo rol: patrón nuevo`. Si el usuario escribe un
hostname cuyo prefijo es de otro rol, warning. Siguiente IP libre en la
subred del hermano (sin gateway ni VIPs MetalLB), siguiente PortChannel
libre en el par de leafs. No inventes rangos. El usuario confirma campos
`auto` (origen en tooltip). Tras el commit, abre Comparar base vs
`wizard/…`.

## 9. Reglas de control

No silencies hallazgos sin `reason`. Catálogo: [docs/rules.md](docs/rules.md).
EOL de Kubernetes: `isot/rules/k8s_eol.yaml`. Endpoints `GET /api/findings`
y `GET /api/rules`. El validador (`python -m isot.validator`) agrupa
hallazgos y solo sale ≠ 0 si hay **errores**; `--strict` también por
warnings; `--format json`. En CI, los warnings salen como annotations.

Overrides: `rule_overrides: [{id, severity, reason}]` en clúster, device o
`topology/index.yaml`. Sin reason se ignora (`RULE-OVR-001`).

Opcional: si el repo de datos declara capas de despliegue en `layers.yaml`
(schema [`schemas/layers.schema.json`](schemas/layers.schema.json);
manifiestos, values, vars de Ansible, `.conf`, modelos propios) o guarda
capturas de estado observado, `isot xref` e `isot drift` las cruzan con el
inventario (`XREF-001`, `DRIFT-OBS-001`) sin escribir nada. La semántica
`merge`/`replace` de los values (`values_strategy`, `replace_keys`,
`K8S-VAL-001`) y los estados `managed`/`drifted`/`manual` están en
[docs/llm/RENDERS.md](docs/llm/RENDERS.md) §9 y, para quien llena el repo, en
[docs/llm/DATA_MODEL.md](docs/llm/DATA_MODEL.md) §4 y §6–§7.

También opcional: `deployments/<sitio|clúster>.yaml`
([`schemas/deployments.schema.json`](schemas/deployments.schema.json)) declara
cómo se despliega lo que el inventario describe (componentes, herramienta,
controlador dueño, versión fijada, entradas externas con su precedencia,
`files` de configuración y fases con `depends_on`); de ahí salen el orden
de aplicación, las reglas `DEP-001` … `DEP-004` y los templates
`gitops-bundle`, `apply-checklist` y `ansible-inventory`.

Los certificados, CA, kubeconfig, tokens y licencias que caducan van en
`artifacts:` del YAML del clúster, no en `inputs` ni en git. Cada ítem
lleva `id` y `kind` (`certificate` | `ca` | `kubeconfig` | `token` |
`license`); `expires_on` (`YYYY-MM-DD`), `renew_before_days` (default 30),
`rotation` (`manual` | `cert-manager` | `rke2` | `external`), `location`
(ruta o puntero, nunca el contenido) y `used_by` (ids de componentes de
ese deployment). Si la fuente no nombra el insumo, no inventes la lista.
Tras renovar, actualiza `expires_on`. `ART-001` avisa fecha ausente,
caducada o dentro de la ventana. `ART-002` avisa `used_by` que no existe
o `components[].files` cuya ruta no está en el repo. El PEM no se
versiona (`HYG-001`). `_artifacts_index.json` es otra cosa: índice de
renders e `_ingest/`.

`components[].files` lista rutas de **este** repo (YAML del clúster,
values, overlay, playbook) que configuran ese paso. ISoT también junta
solo el YAML del clúster, el deployment, las entradas, el template, los
values del release y las fuentes de capa del mismo sitio/clúster. En la
UI, Kubernetes → clúster muestra **Insumos** y el panel **YAML**; clic en
un componente acota los archivos. `GET /api/file?path=` lee YAML/texto y
rechaza PEM, claves y kubeconfig.

El campo `status` (`template`, `draft`, `active`,
`canary`, `deprecated`) habilita la higiene de `LIFE-001`, y `K8S-KEEP-001`
avisa de los recursos `helm.sh/resource-policy: keep` que quedan huérfanos al
apagarlos. Todo en [docs/llm/RENDERS.md](docs/llm/RENDERS.md) §10 y
[docs/llm/DATA_MODEL.md](docs/llm/DATA_MODEL.md) §5, §5.1 y §8–§9.

También opcional, y en el mismo documento §12 (rutas, schemas y snippets en
[docs/llm/DATA_MODEL.md](docs/llm/DATA_MODEL.md) §10–§15):
`sites/<sitio>/fabric/` ([`schemas/fabric.schema.json`](schemas/fabric.schema.json),
`FAB-001` … `FAB-003`), `sites/<sitio>/hardening/vars.yaml`
([`schemas/hardening.schema.json`](schemas/hardening.schema.json), `HARD-001`,
sin secretos), la higiene de artefactos versionados (`HYG-001`; el
`.gitignore` de `isot init --scaffold` ya los cubre), restos al clonar un
sitio (`CLONE-001`; `sites/<sitio>/clone.yaml` no tiene schema), punteros de
evidencia en `evidence/index.yaml`
([`schemas/evidence.schema.json`](schemas/evidence.schema.json), `EVI-001`, el
reporte no se versiona) y procedimientos en `procedures/`
([`schemas/procedures.schema.json`](schemas/procedures.schema.json),
`PROC-001`). El ejemplo de aceptación es `examples/three-layer-repo/`
(sitio ficticio `lab1`): el validador sale 0 con avisos dejados a propósito.

La vista previa del wizard evalúa el estado propuesto. Errores **nuevos**
bloquean Confirmar; warnings nuevos exigen checkbox `accept_warnings`.
Comparar distingue hallazgos añadidos y resueltos entre refs.

## 10. Desarrollo de la herramienta

Lo que corre CI (`.github/workflows/ci.yml`); córrelo antes de abrir un PR:

```bash
pip install -e ".[dev]"
python -m isot.validator --repo examples/demo-repo
python -m isot.indexer --check --repo examples/demo-repo
python -m isot.leakcheck
pytest
cd web && npm ci && npm test && npm run build
```

- **Schemas** (`schemas/*.schema.json`): se generan desde `isot/schemas.py`,
  que importa las constantes de los módulos que validan (severidades de
  override, `connection_rules`, formato de `_ingest/`). Si cambias un campo que
  el validador o la UI leen, actualiza `isot/schemas.py` y ejecuta
  `python -m isot.schemas --write`. `tests/test_schemas.py` falla si los
  archivos quedan desfasados o si un repo de ejemplo (demo, demo-sur, salida
  del wizard, `examples/messy-source/expected-repo`) deja de cumplirlos.
- **Reglas**: una regla nueva se registra con `@rule` en `isot/rules/` y va al
  catálogo de [docs/rules.md](docs/rules.md). Las de ingesta (`ING-*`) viven
  en `isot/rules/ingest.py` y su lógica en `isot/ingest.py`.
- **Ejemplos**: datos ficticios y genéricos (RFC 1918, sin nombres de
  fabricantes, clientes ni productos reales). Si cambias
  `examples/messy-source/source/`, regenera `files[]` de
  `expected-repo/_ingest/state.yaml` con `isot ingest hash --source ...`.
- Mensajes de commit en español. Sin rutas locales en archivos versionados.
