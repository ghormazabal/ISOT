# Modelo de datos para LLM: poblar un repositorio de datos ISoT

Guía de referencia para **cualquier modelo** que llena o mantiene un repositorio
de datos. El inventario base (sitios, devices, topología, clústeres, `_ingest/`)
está en [INGEST.md](INGEST.md). Este documento cubre los bloques **opcionales**
que un repo puede declarar además: capas, despliegue, insumos que caducan
(`artifacts:`), YAML de cada componente (`files`), fabric, hardening,
evidencias, procedimientos, ciclo de vida y los datos que alimentan los
templates de render nuevos.

- Ejemplo de aceptación (ficticio, con avisos dejados a propósito):
  [`examples/three-layer-repo/`](../../examples/three-layer-repo/).
  `python -m isot.validator --repo examples/three-layer-repo` sale **0**.
  Los avisos (`XREF-001`, `K8S-VAL-001`, `DRIFT-OBS-001`, `CLONE-001`) y la
  deriva `manual` están ahí para verse, no para copiarlos a un repo limpio.
- Ejemplo que cubre los bloques de esta guía en dos sitios ficticios
  (`core1` y `edge2`), con un solo desfase observado a propósito, insumos
  de clúster y YAML de cada componente:
  [`examples/showcase-repo/`](../../examples/showcase-repo/).
- Escribir templates de render (Jinja): [RENDERS.md](RENDERS.md).
- Catálogo de reglas: [docs/rules.md](../rules.md).
- Schemas (JSON Schema 2020-12, generados desde el código): [`schemas/`](../../schemas/).

No inventes inventario. Si la fuente no describe un bloque de esta guía, **no
creas el archivo**. Si lo describe y falta un campo, sigue §17.

Los nombres de campo son los que lee el código. Los snippets de abajo están
comprobados contra el schema que indica el cierre del bloque (excepto los
marcados `none`: no tienen schema).

---

## 1. Estructura del repositorio de datos

```
sites.yaml                                          # catálogo (§ INGEST 1.3)
sites/<sitio>/topology/index.yaml                   # subredes, VLANs, services, cloned_from
sites/<sitio>/devices/<tipo>/<HOSTNAME>.yaml
sites/<sitio>/clusters/<cluster_name>.yaml
sites/<sitio>/cluster-templates/<nombre>/template.yaml    # opcional, solo de ese sitio
cluster-templates/<nombre>/template.yaml                  # opcional, global
cluster-templates/<nombre>/values/<archivo>.yaml          # values Helm citados por values_ref
site-templates/<id>/topology/index.yaml                   # opcional, wizard

sites/<sitio>/clone.yaml                            # opcional, origen del clon (§13)
sites/<sitio>/fabric/*.yaml                         # opcional, ASN / VXLAN / peers (§10)
sites/<sitio>/hardening/vars.yaml                   # opcional, vars.yaml o vars.yml (§11)

layers.yaml                                         # opcional, capas y observed: (§6)
layers/<capa>/...                                   # fuentes que cita layers.yaml
observed/<sitio>/<clúster>/<release>.yaml           # opcional, convención de captura (§6)
deployments/<sitio|clúster>.yaml                    # opcional, modelo de despliegue (§8)
evidence/index.yaml                                 # opcional, solo punteros (§14)
procedures/*.yaml                                   # opcional (§15)

renders.yaml                                        # opcional, instancias de render (RENDERS.md)
sites/<sitio>/renders.yaml                          # opcional
manifest-templates/<id>/                            # opcional, copia editable de un template
rendered/                                           # salida de renders; no la edites a mano

_ingest/state.yaml | provenance.yaml | gaps.yaml
**/_*_index.json                                    # generados por isot index; no se editan
```

Todo lo que no está marcado arriba como opcional es el inventario de
[INGEST.md](INGEST.md) §1.1. Archivos y carpetas que empiezan por `_` no se
cargan como inventario.

`isot init --scaffold DIR` crea el repo vacío, la CI y un `.gitignore` con los
patrones de §12. No copies secretos ni los archivos que ese ignore excluye.

---

## 2. Bloque → ruta → schema → comando → reglas

`isot validate --repo R --schemas` aplica el schema solo si el archivo existe.
`clone.yaml`, el contenido de `layers/<capa>/`, `observed/` y los values de un
chart **no** tienen schema: los leen las reglas, no `INV-SCH-001`.

| Bloque | Ruta | Schema | Consulta | Reglas |
| --- | --- | --- | --- | --- |
| Topología, `services`, `cloned_from` | `sites/<s>/topology/index.yaml` | `topology.schema.json` | `isot validate --repo R --schemas` | `XREF-001`, `CLONE-001`, `HARD-001` (el canónico) |
| Clúster, `values_overrides`, `status`, `artifacts` | `sites/<s>/clusters/<nombre>.yaml` | `cluster.schema.json` | igual | `K8S-VAL-001`, `K8S-KEEP-001`, `LIFE-001`, `DRIFT-OBS-001`, `ART-001`, `ART-002` |
| Cluster-template, charts | `cluster-templates/<n>/template.yaml` (o bajo el sitio) | `cluster-template.schema.json` | igual | `INV-HELM-001`, `K8S-VAL-001`, `LIFE-001` |
| Capas | `layers.yaml` | `layers.schema.json` | `isot xref --repo R` | `XREF-001`, `LIFE-001` |
| Captura observada | `observed:` en `layers.yaml`, o `observed/<s>/<c>/<release>.yaml` | el puntero va en `layers.schema.json`; el YAML de values no | `isot drift --repo R` | `DRIFT-OBS-001` |
| Despliegue, `components[].files` | `deployments/<id>.yaml` | `deployments.schema.json` | `isot deployments --repo R` y `isot validate` | `DEP-001` … `DEP-004`, `ART-002`; hostnames también `XREF-001` |
| `resource-policy: keep` | values del clúster, o un manifiesto en una fuente `k8s` / en `rendered/` | no (es contenido) | `isot validate` | `K8S-KEEP-001` |
| Fabric | `sites/<s>/fabric/*.yaml` | `fabric.schema.json` | `isot validate --schemas` | `FAB-001` error, `FAB-002` error, `FAB-003` aviso |
| Hardening del sitio | `sites/<s>/hardening/vars.yaml` (o `vars.yml` si no hay `.yaml`) | `hardening.schema.json` | igual | `HARD-001` |
| Hardening en una capa | `vars.yaml` / `vars.yml` de una fuente `ansible-vars` | no | `isot validate` | `HARD-001` (el del sitio sí pasa por schema) |
| Clonado | `sites/<s>/clone.yaml` y/o `topology.site.cloned_from` | no (`cloned_from` de la topología sí) | `isot validate` | `CLONE-001` |
| Evidencias | `evidence/index.yaml` (o `index.yml`) | `evidence.schema.json` | igual | `EVI-001`; el reporte en git es `HYG-001` |
| Procedimientos | `procedures/*.yaml` | `procedures.schema.json` | igual | `PROC-001` |
| Higiene | cualquier archivo versionado que §12 lista | no | `isot validate` (`git ls-files`) | `HYG-001` error |
| Huecos | `_ingest/gaps.yaml` | `ingest-gaps.schema.json` | `isot ingest check --repo R` | `ING-GAP-001`, `ING-FMT-001`, `ING-REF-001` |

Severidad que cambia el exit de `isot validate`: solo los **errores** (exit 1).
Los avisos salen y el exit sigue en 0, salvo `--strict`.

---

## 3. `services` y `cloned_from`

En `sites/<sitio>/topology/index.yaml`, `services` es el lugar canónico de los
endpoints del sitio. `XREF-001` y `HARD-001` comparan contra esto.

```yaml topology.schema.json
site:
  id: lab1
  description: Laboratorio ficticio
  infra_range: 10.0.8.0/24
  dns_servers:
    - 10.0.8.13
  ntp_servers:
    - 10.0.8.11
  cloned_from: edge1
services:
  syslog:
    - 10.0.8.10
  ntp:
    - 10.0.8.11
  dns:
    - 10.0.8.13
subnets:
  - name: MGMT
    cidr: 10.0.8.0/24
    vlan: 100
    gateway: 10.0.8.1
vlans:
  - {id: 100, name: MGMT, subnet: MGMT}
```

- Claves admitidas: `syslog`, `ntp`, `dns`. Cada una es una lista de strings
  (IP o hostname, puerto opcional). No inventes una cuarta clave esperando
  que una regla la lea.
- Si `services.dns` no está, el canónico de DNS cae a `site.dns_servers`.
  Si `services.ntp` no está, cae a `site.ntp_servers`. **Syslog no tiene
  respaldo**: sin `services.syslog` no se compara syslog.
- Una lista vacía no dispara el respaldo (la clave está declarada). Para usar
  el respaldo, omite la clave.
- `HARD-001` solo compara syslog y NTP, y solo si los dos lados tienen valor.
  Si la topología no declara ese servicio, no hay hallazgo.
- `site.cloned_from` es el id del sitio o de la plantilla de origen (§13).
  `clone.yaml` pesa más si trae `cloned_from`.

El resto de la topología (subredes, VLANs, devices, `connection_rules`) sigue
en [INGEST.md](INGEST.md) §1.4–§1.10.

---

## 4. `values_strategy` y `replace_keys`

Por defecto los values del clúster se **deep-merge** con los del chart: los
mapas se combinan; las listas y los escalares del override sustituyen a los
del chart. No declares otra estrategia si la fuente no dice que el motor de
despliegue **reemplaza** el árbol.

| Clave | Dónde | Valores |
| --- | --- | --- |
| `values_strategy` | `charts[]` del cluster-template, o el elemento de `values_overrides` del clúster | `merge` (defecto) \| `replace` |
| `replace_keys` | los mismos dos sitios | lista de rutas con punto (`customValues`, `ingress.hosts`) |

Precedencia (`isot/helm.py`, `resolve_strategy`):

1. `values_strategy` del override del clúster, si está.
2. Si no, la del chart.
3. Si ninguna está, `merge`.
4. `replace_keys`: si el override trae una lista **no vacía**, esa lista
   sustituye a la del chart (no se suma). Si el override la omite o va `[]`,
   vale la del chart.

Efecto:

- `replace` tira los defaults del chart y deja solo el override. Las claves
  de primer nivel que no repites se pierden.
- `replace_keys` hace lo mismo **solo dentro de esos bloques**. Fuera del
  bloque sigue el deep-merge. Dentro, las claves hermanas del default que no
  repites se pierden.
- Esas claves salen en el diff con estado `dropped`. `K8S-VAL-001` (aviso)
  las lista. La regla mira el primer nivel de cada bloque reemplazado.

Cómo no disparar `K8S-VAL-001`:

- Si la fuente no dice que ese release o ese bloque se reemplaza, **omite**
  `values_strategy` y `replace_keys`. No pongas `merge` «por si acaso» ni
  adivines `replace`.
- Si la fuente sí dice que se reemplaza, repite en el override las claves
  hermanas de los defaults que quieras conservar.

Defaults del chart (archivo citado por `values_ref`; este YAML no tiene
schema):

```yaml none
customValues:
  ingress:
    enabled: true
  hosts:
    - apps.lab1.example.invalid
  replicas: 2
image:
  tag: "1.4.2"
```

Chart. `replace_keys` solo va si la fuente documenta el reemplazo de
`customValues`:

```yaml cluster-template.schema.json
template_name: lab1-apps
distro: rke2
kubernetes_version: v1.35.2
charts:
  - name: apps
    repo: oci://registry.example.invalid/charts
    chart: apps
    version: "1.4.2"
    namespace: apps
    replace_keys: [customValues]
    values_ref: values/apps.yaml
```

Override que **repite** `ingress` y `hosts` (las hermanas de `replicas` dentro
de `customValues`). `image` no hace falta repetirla: está fuera del bloque y
se combina. No declares `status` ni `values_strategy` si la fuente no los da
(`values_strategy` ausente hereda la del chart; aquí el chart tampoco la
declara, así que el efectivo es `merge` más el bloque `customValues`).

```yaml cluster.schema.json
cluster_name: lab1-apps
kind: kubernetes
template_ref: lab1-apps
pod_cidr: 10.42.0.0/16
service_cidr: 10.43.0.0/16
values_overrides:
  - release: apps
    replace_keys: [customValues]
    values_inline:
      customValues:
        ingress:
          enabled: true
        hosts:
          - apps.lab1.example.invalid
        replicas: 1
```

Un override que dejara `customValues: {replicas: 1}` sin `ingress` ni `hosts`
es el caso de `K8S-VAL-001`. El ejemplo `examples/three-layer-repo/` lo deja
así a propósito: no lo copies.

`values_strategy: replace` en el override (y sin `replace_keys`) sustituye el
árbol entero: hay que repetir también las hermanas de primer nivel (`image`,
`customValues`, …). El del clúster pisa al del chart.

Campos del chart y del clúster que ya documenta [INGEST.md](INGEST.md) §1.6 y
§1.7 siguen igual (`name`, `version`, `values_ref`, `values_inline`, NADs,
pools). `metallb.mode` no está en la lista de propiedades del schema y se
acepta igual (el schema admite claves extra): lo lee el template
`metallb-pools` (§16). Solo ponlo si la fuente dice `L2` o `BGP`.

---

## 5. `status`

Opcional. Los mismos cinco valores van en el clúster, el cluster-template
(el documento, no cada chart), el `template.yaml` de un render, la instancia
de `renders.yaml`, la capa de `layers.yaml`, `deployments/<id>.yaml` y cada
componente:

| status | significado |
| --- | --- |
| `template` | plantilla para clonar; no es un despliegue real |
| `draft` | borrador en curso |
| `active` | en uso |
| `canary` | variante en validación (un lote, un nodo) |
| `deprecated` | se va a retirar |

Si la fuente no lo dice, **omite la clave**. No escribas `active`: el código
trata lo ausente como active y `LIFE-001` no marca lo ausente.

`LIFE-001` (aviso) sí marca:

- `draft` con más de 90 días (fecha del último commit de ese archivo; sin git
  no marca nada);
- `template`, o un archivo `*-TEMPLATE.*`, que nadie referencia;
- `deprecated` que sigue referenciado;
- una carpeta junto a las capas que `layers.yaml` no declara (`otros/`,
  `misc/`, …). Las capas descubiertas (por ejemplo `deployments/`) no cuentan
  como «sin declarar».

---

## 5.1 `artifacts` del clúster

Opcional, en `sites/<sitio>/clusters/<nombre>.yaml`. Declara certificados y
otros insumos que **caducan o se renuevan**. Solo metadatos: ISoT no lee el
PEM, la clave ni el kubeconfig, y esos archivos no se versionan (`HYG-001`,
§12).

No confundas esto con `_artifacts_index.json`: ese índice lista
`manifest-templates/`, `renders.yaml`, `rendered/` y `_ingest/`. Los
insumos de caducidad viven en `artifacts:` del YAML del clúster.

Si la fuente no nombra el insumo, **no inventes** la lista. Si nombra el
certificado y no da la fecha, declara el insumo, omite `expires_on` y abre
un hueco (§17). Tras una renovación, actualiza `expires_on` (y `issuer` /
`subject` si cambiaron).

```yaml cluster.schema.json
artifacts:
  - id: rke2-server-ca
    kind: ca
    subject: CN=rke2-server-ca
    issuer: CN=rke2-server-ca
    expires_on: "2028-06-01"
    renew_before_days: 90
    rotation: rke2
    location: /var/lib/rancher/rke2/server/tls/server-ca.crt
    used_by: [baseline]
    description: CA del API. El PEM no se versiona.
  - id: ingress-tls
    kind: certificate
    subject: CN=platform.lab1.example.invalid
    issuer: CN=lab-ca.example.invalid
    expires_on: "2027-09-15"
    rotation: cert-manager
    location: secret platform/ingress-tls
    used_by: [platform-chart]
  - id: admin-kubeconfig
    kind: kubeconfig
    subject: system:admin
    expires_on: "2027-12-01"
    rotation: rke2
    location: /etc/rancher/rke2/rke2.yaml
    used_by: [handoff]
    description: El archivo no entra en git.
```

| Campo | Obligatorio | Valores |
| --- | --- | --- |
| `id` | sí | `^[a-z0-9][a-z0-9._-]{0,62}$`, único en esa lista |
| `kind` | sí | `certificate` \| `ca` \| `kubeconfig` \| `token` \| `license` |
| `subject` | no | CN o identidad, si la fuente la da |
| `issuer` | no | emisor, si la fuente lo da |
| `expires_on` | no | `YYYY-MM-DD`. Sin fecha, `ART-001` |
| `renew_before_days` | no | entero ≥ 0; si falta, 30 |
| `rotation` | no | `manual` \| `cert-manager` \| `rke2` \| `external` |
| `location` | no | ruta en el nodo o puntero (`secret ns/name`, `vault:…`); nunca el contenido |
| `used_by` | no | ids de `components[].id` del deployment **de ese clúster** |
| `description` | no | una línea; sin secretos |

Qué declarar, si la fuente lo describe:

| Insumo típico | `kind` | `rotation` habitual |
| --- | --- | --- |
| CA del API / etcd | `ca` | `rke2` o `manual` |
| Certificado serving del API, kubelet, etcd | `certificate` | `rke2` o `manual` |
| TLS de Ingress o webhook | `certificate` | `cert-manager` o `manual` |
| kubeconfig de admin o de un operador | `kubeconfig` | `rke2` o `external` |
| token de un ServiceAccount o de CI | `token` | `external` o `manual` |
| licencia de un producto | `license` | `manual` o `external` |

Estados que calcula ISoT (fecha de hoy):

| `state` | Condición | UI |
| --- | --- | --- |
| `ok` | faltan más días que `renew_before_days` | vigente |
| `renew` | faltan `renew_before_days` o menos, y aún no caducó | renovar |
| `expired` | `expires_on` ya pasó | caducado |
| `unknown` | no hay `expires_on` | sin fecha |

Reglas (aviso; no cambian el exit de `validate`):

| Regla | Qué marca |
| --- | --- |
| `ART-001` | lista ilegible, `id`/`kind` inválido, id duplicado, fecha mal formada, falta `expires_on`, ya caducó, o entra en la ventana |
| `ART-002` | `used_by` cita un componente que no está en `deployments/` de ese clúster, o el clúster no tiene deployment |

La ficha del clúster (`GET /api/sites/{sitio}/clusters/{nombre}`) devuelve
`artifacts` con `days_left` y `state`, y `artifact_errors` si el bloque no
se pudo leer. En Kubernetes → clúster, el panel Detalle lista **Insumos**.
`used_by` es clicable y abre ese componente.

Ejemplo ficticio: `examples/showcase-repo/sites/core1/clusters/core1-platform.yaml`
(`rke2-server-ca`, `rke2-serving`, `ingress-tls`, `admin-kubeconfig`).

## 6. `layers.yaml` y estado observado

Opcional, en la raíz del repo de datos. ISoT solo lo lee: no reescribe capas
ni capturas. Schema: `schemas/layers.schema.json`.

```yaml layers.schema.json
version: 1
layers:
  - id: infraestructura
    description: Modelos de fabric y mirrors del runtime
    path: layers/infraestructura
    site: lab1
    sources:
      - {id: fabric, dialect: model, path: models/fabric.yaml}
      - {id: mirrors, dialect: env, path: registries.env}
  - id: operacion
    description: Manifiestos y overlay del clúster
    path: layers/operacion
    site: lab1
    cluster: lab1-apps
    sources:
      - {id: manifests, dialect: k8s, path: manifests}
      - {id: overlay, dialect: helm-values, path: values-lab1-apps.yaml}
  - id: hardening
    description: Baseline de Ansible
    path: layers/hardening
    site: lab1
    sources:
      - {id: vars, dialect: ansible-vars, path: hardening/lab1/vars.yml}
observed:
  - id: lab1-apps-live
    path: observed/lab1/lab1-apps/apps.yaml
    site: lab1
    cluster: lab1-apps
    release: apps
```

- `version` es `1` si se escribe.
- `layers[].id` y `sources[].id`: `^[a-z0-9][a-z0-9._-]{0,62}$`.
- `layers[].path`: carpeta relativa a la **raíz del repo de datos**.
- `sources[].path`: archivo o carpeta relativa a `layers[].path`. Sin `..`,
  sin salir del repo.
- `site` / `cluster` en la capa o en la fuente: contra qué inventario se cruza.
  La fuente hereda los de la capa si los omite.
- Dialectos (exactos):

| dialect | qué es |
| --- | --- |
| `k8s` | manifiestos Kubernetes (multi-documento) |
| `helm-values` | YAML de values |
| `ansible-vars` | `vars.yml`, `group_vars`, inventarios YAML |
| `env` | `clave=valor` en `.env` o `.conf` |
| `model` | YAML de un modelo propio (fabric, registries, playbooks) |

Elige el dialecto por el tipo de archivo. No marques un `.env` como `model`
ni un manifiesto como `helm-values`. El ejemplo de tres capas usa `model`
para `registries.yaml`; el snippet de arriba usa `env` solo para mostrar ese
dialecto.

Los parsers son tolerantes (un archivo ilegible se salta). De cada archivo
solo se extraen valores compartidos: IPs, CIDRs, VLANs, hostnames y endpoints
de syslog, NTP y DNS. `XREF-001` (aviso) compara eso con el inventario: IP
fuera de las subredes del sitio, CIDR o VLAN que no está en la topología,
hostname que no es device, nodo ni clúster, endpoint distinto del canónico, o
el mismo endpoint con valores distintos entre capas.

`deployments/*.yaml` entra solo como capa `model` descubierta: sus hostnames
y grupos los cruza `XREF-001` aunque no los cites en `layers.yaml`.

### Capturas (`observed:`)

Un YAML con los values **vivos** exportados del clúster, no el catálogo del
template. Dos formas, equivalentes:

1. Entrada `observed:` (ruta relativa a la raíz del repo). `release` vacío
   compara con todos los releases del template.
2. Convención, sin declararla: `observed/<sitio>/<clúster>/<release>.yaml`
   (exactamente esos tres segmentos). El id descubierto es
   `<sitio>-<clúster>-<release>` en minúsculas.

`isot drift` compara la captura con el overlay declarado (respetando
`values_strategy` / `replace_keys`) y `DRIFT-OBS-001` (aviso) lista las rutas
que difieren. Si no hay captura, no hay hallazgo: no fabrices un `observed/`
con los mismos values «para que cuadre».

---

## 7. Cuándo correr `isot xref` e `isot drift`

Son de solo lectura. No escriben en el repo ni en el otro repo.

`isot xref --repo R` cuando existe `layers.yaml`, hay fuentes bajo `layers/`
o hay `deployments/` con hostnames o grupos. Cruza valores compartidos con el
inventario.

```bash
isot xref --repo R                  # texto
isot xref --repo R --format json
```

Exit: **0** sin desfases; **1** si hay `mismatches` o errores de lectura;
**2** si no resuelve el repo (`--all` no vale: un repo por invocación). El 1
no es un fallo de formato: es un desfase a revisar. No borres datos de la
fuente para forzarlo a 0. Si la capa tiene razón y el inventario no, el
cambio va al inventario (y al revés).

`isot xref --repo A --against B` compara los valores compartidos de dos repos
de datos. `B` es un id de `isot.yaml` o una ruta a otro clon. No escribe en
ninguno. Exit **0** sin diferencias, **1** si las hay, **2** si `--against` no
es un id ni una carpeta.

`isot drift --repo R` cuando hay carpetas de capas, salidas de render
(`rendered/` o el `target_dir`) o capturas observadas.

| estado | significado | ¿cambia el exit? |
| --- | --- | --- |
| `managed` | un render de ISoT lo genera y el archivo coincide | no |
| `drifted` | un render lo genera y está modificado a mano | sí, exit 1 |
| `manual` | existe y ningún render lo genera | no |
| `missing` | un render lo genera y no está escrito | no |

Exit **1** también si una captura observada difiere o si hay errores de
lectura. Exit **2** si no resuelve el repo. `--status managed` (repetible)
solo filtra la lista impresa; el exit mira el informe completo.

Clasificar es de solo lectura. Un ejemplo que vive dentro del árbol de ISoT
se compara igual: si el archivo coincide con el render, queda `managed`.
Escribir esa salida sigue rechazado (el destino no puede resolver dentro de
la instalación); se genera fuera y se copia al ejemplo.

Un archivo `manual` lo escribió otro motor o una persona. No lo borres ni
inventes una instancia de render para «adoptarlo» si la fuente no dice que
ISoT lo genera. En el ejemplo de tres capas,
`layers/operacion/manifests/metallb-pools.yaml` es `manual` a propósito y la
captura trae `replicas: 3` contra un overlay de `1` (`DRIFT-OBS-001`): por eso
`isot drift` sale 1 ahí.

---

## 8. `deployments/<sitio|clúster>.yaml`

Opcional. El inventario dice qué hay; este archivo dice cómo se aplica.
Schema: `schemas/deployments.schema.json`. El nombre del archivo es el `id`
si omites `id`.

```yaml deployments.schema.json
version: 1
id: lab1-apps
site: lab1
cluster: lab1-apps
description: Despliegue ficticio del clúster de aplicaciones de lab1.
inputs:
  - id: version
    kind: file-txt
    path: layers/hardening/hardening_version.txt
    precedence: 10
    description: El wrapper lee este archivo y pisa lo que diga el repo.
phases:
  - {id: bootstrap}
  - {id: day-1, depends_on: [bootstrap]}
components:
  - id: baseline
    tool: ansible
    phase: bootstrap
    owner: ansible
    hosts: [lab1-node-01]
    groups: [lab1_bm]
    inputs: [version]
  - id: apps
    tool: helm
    phase: day-1
    owner: helm
    release: apps
    version: "1.4.2"
    depends_on: [baseline]
    inputs: [version]
```

Omite `cluster` para un modelo de **sitio** (un archivo por sitio, sin
clúster). El contexto de render elige el del clúster si la instancia trae
`cluster` y existe; si no, el del sitio.

| Campo | Valores |
| --- | --- |
| `components[].tool` | `helm` \| `gitops` \| `kubectl` \| `ansible` |
| `components[].owner` | `gitops` \| `fleet` \| `managedchart` \| `helm` \| `kubectl` \| `ansible` \| `manual` |
| `phase` / `phases[].id` | canónicas: `bootstrap`, `day-1`, `day-2`, `cutover`. Otra solo si está declarada en `phases` |
| `inputs[].kind` | `file-txt` \| `file-conf` \| `ci-var` |
| `inputs[].precedence` | entero. El **mayor** pisa al menor |

`owner` es quién reconcilia (y revierte un cambio manual). Si la fuente no lo
nombra, omite la clave. No pongas `manual` por defecto.

`version` en componentes `helm` y `gitops`: fíjala con lo que diga la fuente
(`"1.4.2"`). Si la fuente no la da, omite el campo y abre un hueco (§17): no
escribas `latest`, `*`, `main`, `master`, `head`, `stable`, `edge`, `dev` ni
`devel`. Esos valores y la versión vacía disparan `DEP-003` (aviso) solo en
`helm` y `gitops`. `kubectl` y `ansible` no exigen versión.

### 8.1 YAML de configuración de cada componente

`components[].files` es una lista de rutas **relativas a la raíz de este
repo**. Cada ruta es un archivo que configura ese componente: YAML del
clúster, values del chart, overlay de una capa, playbook, inventario,
manifiesto, procedimiento. Si la fuente no dice qué archivo usa el paso,
omite `files` (ISoT igual junta el YAML del clúster, el del deployment, las
entradas, el template y los values del release).

```yaml deployments.schema.json
version: 1
id: core1-platform
site: core1
cluster: core1-platform
components:
  - id: platform-chart
    tool: helm
    phase: day-2
    owner: helm
    release: platform
    version: "1.2.0"
    files:
      - cluster-templates/platform/values/platform.yaml
      - layers/operacion/values-core1-platform.yaml
      - sites/core1/clusters/core1-platform.yaml
```

Reglas de escritura:

- La ruta tiene que existir. Si no, `ART-002` (aviso).
- No cites `.pem`, `.key`, `.crt`, `.csr`, `.p12` ni `kubeconfig*`: esos
  archivos no se versionan (`HYG-001`) y la API de lectura los rechaza.
- Un mismo archivo puede aparecer en varios componentes (el YAML del
  clúster suele alimentar baseline, helm y kubectl).
- `inputs[].path` es la entrada externa del wrapper (`file-txt` /
  `file-conf`). `files` es la configuración que el componente aplica.
  No mezcles los dos: un certificado no va en `inputs` ni en `files`.
- Los insumos que caducan van en `artifacts:` del YAML del clúster (§5.1).

Qué junta ISoT en `config_files` de la ficha del clúster (sin inventar
rutas):

| `role` | Origen |
| --- | --- |
| `cluster` | `sites/<sitio>/clusters/<nombre>.yaml` |
| `deployment` | `deployments/<id>.yaml` de ese clúster |
| `input` | `inputs[].path` de ese deployment |
| `component` | `components[].files` y `source` si parece una ruta de archivo |
| `template` | `template.yaml` resuelto por `template_ref` |
| `values` | `values_ref` o `values/<release>.yaml` de cada chart; `component` es el id cuyo `release` coincide |
| `layer` | fuentes de `layers.yaml` cuyo `site`/`cluster` coinciden (archivo o carpeta, tope 40) |

Cada fila trae `path`, `role`, `component` (o `null`), `exists` y
`readable`. `readable` es verdadero solo para `.yaml`, `.yml`, `.txt`,
`.conf`, `.env`, `.md`, `.json`, `.cfg` que no sean secreto.

En la UI: Kubernetes → clúster muestra el YAML del estado deseado debajo
del grafo. Clic en un componente acota la lista a sus `files` más el YAML
del clúster, el deployment, el template y las entradas. El panel Detalle
lista **YAML de configuración**. `GET /api/file?path=` devuelve el texto;
PEM, claves y kubeconfig responden 403.

Ejemplo ficticio: `examples/showcase-repo/deployments/core1-platform.yaml`.

`inputs`: cada entrada necesita `precedence` distinto. Sin él, o repetido,
`DEP-004` (aviso). `file-txt` y `file-conf` llevan `path` (archivo de **este**
repo); si no existe, `DEP-004`. `ci-var` lleva `name` (el de la variable); sin
`name`, `DEP-004`. Los componentes citan el id en `inputs`.

Orden de aplicación: primero las fases (las de `phases`, o el orden canónico
si no las declaras) y dentro de cada fase los `depends_on` entre componentes.

Reglas (las emite `isot validate`, no el exit de `isot deployments`):

| Regla | Severidad | Qué |
| --- | --- | --- |
| `DEP-001` | error | sitio, clúster, fase, componente de `depends_on` o `release` del cluster-template inexistente; YAML ilegible o id/kind/tool inválido. Aviso si un componente depende de otro de una fase posterior |
| `DEP-002` | error | ciclo entre componentes o entre fases |
| `DEP-003` | aviso | versión sin fijar en `helm` / `gitops` |
| `DEP-004` | aviso | entrada citada que no existe, archivo ausente, `ci-var` sin `name`, `precedence` ausente o repetida |
| `ART-002` | aviso | `components[].files` apunta a un archivo que no existe en este repo |

```bash
isot deployments --repo R
isot deployments --repo R --format json
```

Exit **0** si el YAML se lee (aunque `DEP-003` sea un aviso del validador).
Exit **1** si el informe trae `errors` (archivo ilegible, id o `kind`
inválido, …). Esos mismos textos salen también como `DEP-001`. Exit **2** si
no resuelve el repo. Sin la carpeta, imprime que no hay modelo y sale 0.

Templates que lo leen: `gitops-bundle`, `apply-checklist` y los grupos extra
de `ansible-inventory` (§16).

---

## 9. `helm.sh/resource-policy: keep`

No es un archivo. Es una anotación en values o en un manifiesto.

`K8S-KEEP-001` (aviso) salta en dos sitios:

1. Un bloque del values efectivo con `keep` o `resourcePolicy: keep` y
   `enabled: false`.
2. Un documento YAML con la anotación `helm.sh/resource-policy: keep` en una
   fuente `dialect: k8s` de `layers.yaml`, o en una carpeta de salida de
   renders, que está apagado (`enabled: false`, `spec.suspend: true` o
   `spec.paused: true`) o cuyo release coincide con un bloque apagado en los
   values.

Helm no borra ese objeto al quitarlo del release. ISoT solo avisa: la limpieza
es manual. No pongas `keep` si la fuente no lo trae. Si lo trae y el recurso
sigue habilitado, no hay hallazgo.

---

## 10. Fabric (`sites/<sitio>/fabric/`)

Opcional. Sin la carpeta, el sitio no tiene fabric y el template
`fabric-switch` escribe `{"site": "…", "fabric": null}`. Puede partirse en
varios YAML dentro de la carpeta. Schema: `schemas/fabric.schema.json`.

```yaml fabric.schema.json
version: 1
roles:
  spine:
    asn: 65001
  leaf:
    asn: 65002
  border:
    asn: 65003
vxlan:
  - {vlan: 100, vni: 10100, name: mgmt}
peers:
  - name: upstream-a
    remote_asn: 64512
    peer_ip: 192.0.2.1
    local_ip: 192.0.2.2
    description: Peer de documentación (TEST-NET-1).
syslog:
  - 10.0.8.10
ntp:
  - 10.0.8.11
```

- Roles admitidos: `spine`, `leaf`, `border`. El valor es un entero ASN
  (1..4294967294) o `{asn, private}`. `private` por defecto es `true` en un
  rol.
- `vxlan[]` exige `vlan` (1–4094) y `vni` (entero ≥ 1). La VLAN tiene que
  existir en la topología.
- `peers[]` exige `name`, `remote_asn`, `peer_ip`. `local_ip` y `description`
  son opcionales. `private: true` en un peer exige ASN privado; si lo omites,
  no se exige (un peer de documentación puede usar 64512 sin marcar `private`).
- ASN privado (RFC 6996): 64512–65534 o 4200000000–4294967294.

| Regla | Severidad | Qué |
| --- | --- | --- |
| `FAB-001` | error | VNI repetido, o YAML ilegible |
| `FAB-002` | error | VLAN del mapeo ausente en la topología |
| `FAB-003` | aviso | ASN de rol (privado por defecto) o peer con `private: true` fuera del rango privado |

No inventes ASN ni VNI. Si la fuente no trae fabric, no crees la carpeta.

---

## 11. Hardening

Opcional, **sin secretos** (passwords, hashes, claves, tokens). Dos sitios, el
primero que exista en el sitio gana para la carga del sitio:

1. `sites/<sitio>/hardening/vars.yaml`, o `vars.yml` si no hay `.yaml`.
   Este archivo sí pasa por `hardening.schema.json`. No crees los dos.
2. Un `vars.yaml` o `vars.yml` dentro de una fuente `dialect: ansible-vars`
   de `layers.yaml`. Lo lee `HARD-001`; no pasa por el schema de hardening.

```yaml hardening.schema.json
version: 1
mode: audit
skip_tags:
  - networking
users:
  - name: ops
    groups: [wheel]
policies:
  - id: baseline
    enabled: true
    description: Baseline genérico de laboratorio
syslog:
  - 10.0.8.10
ntp:
  - 10.0.8.11
```

- `mode`: `audit` o `remediate`. Si la fuente no lo dice, omite la clave.
  Otro valor, o un YAML ilegible, es `HARD-001` **error**.
- `users` y `policies`: string, o mapa con `name` / `id`.
- `syslog` y `ntp`: lista de strings, o mapa `{enabled, servers}`.
- `HARD-001` **aviso** si syslog o NTP no coinciden con `topology.services`
  (mismo conjunto de hosts; un puerto `:514` se ignora al comparar). Sin
  canónico en la topología, no hay hallazgo. No «arregles» el hardening
  inventando el endpoint de la topología, ni al revés: los dos tienen que
  salir de la fuente. Si discrepan, es un conflicto (§17, `kind: conflict`).

---

## 12. Higiene (`HYG-001`)

`HYG-001` (error) mira `git ls-files`. Sin repositorio git no hay nada que
marcar. Estos archivos **no se commitean**:

| Patrón | Motivo |
| --- | --- |
| `*.bak`, `*.orig`, `backups/` | backups |
| `evidence/*` salvo `evidence/index.yaml` y `evidence/index.yml` | evidencia |
| `reports/`, `*.html` | reportes |
| `.cache/`, `*.cache`, `.pytest_cache/`, `*.pyc` | cachés |
| `*.key`, `*.crt`, `*.csr`, `*.p12`, `*.pem` | material criptográfico |
| `kubeconfig*` | kubeconfig |

`isot init --scaffold` ya los pone en `.gitignore`. El índice
`evidence/index.yaml` sí se versiona: solo lleva punteros (§14). El HTML, el
PDF o el log del reporte no.

Además de `HYG-001`, no copies secretos aunque la clave tenga otro nombre
([INGEST.md](INGEST.md) §3.5, `ING-SEC-001`). En hardening, registries y
values, las credenciales se quedan fuera: referencia (`${VAR}`, `vault:…`) o
hueco, nunca el valor.

La caducidad de un certificado o kubeconfig **sí** se versiona, como
metadatos en `artifacts:` (§5.1). El archivo `.crt` / `.pem` / kubeconfig
no. `location` puede citar la ruta en el nodo o el nombre del Secret; no
pegues el PEM en `description`.

---

## 13. Clonado (`CLONE-001`)

Si el sitio se copió de otro, declara el origen. No tiene schema propio.

```yaml none
cloned_from: edge1
```

Ruta: `sites/<sitio>/clone.yaml`. El mismo dato puede ir en
`topology.site.cloned_from` (§3). Si `clone.yaml` trae `cloned_from`, ese
valor gana. El código también acepta un string pelado en `clone.yaml`; usa el
mapa.

`CLONE-001` (aviso) recorre el YAML del sitio y el de las capas que lo
declaran, y marca un id, grupo, repo o prefijo de hostname de **otro sitio del
catálogo** o de ese `cloned_from`. Las claves `connected_to`, `dci_peer` y el
propio `cloned_from` no se marcan. Claves sensibles (comparación por prefijo):
`hostname`, `repo`, `repository`, `git_repo`, `chart_repo`, `group`, `groups`,
`aliases`, `prefix`, `hostname_prefix`. El resto solo si el valor **es** el id
extranjero.

Sin otro sitio en el catálogo y sin `cloned_from`, la regla no inventa un
origen. No rellenes `cloned_from` si la fuente no dice que el sitio se copió.
Si se copió, renombra grupos y prefijos (`edge1_bm` en un sitio `lab1` es el
aviso que el ejemplo deja a propósito).

---

## 14. Evidencias

`evidence/index.yaml` solo guarda punteros. Schema:
`schemas/evidence.schema.json`.

```yaml evidence.schema.json
version: 1
runs:
  - id: lab1-audit-2026-12-01
    commit: 0123456789abcdef
    date: "2026-12-01"
    tool: audit-runner
    report: https://reports.example.invalid/lab1/2026-12-01
    result: pass
    site: lab1
    note: corrida de laboratorio; el reporte no está en git
```

Obligatorios por corrida: `id`, `date` (`YYYY-MM-DD`), `tool`, `report`,
`result` (`pass` \| `fail` \| `unknown`). `commit` es un SHA hex de 7–64
caracteres o `local`. `report` es una URL (`https://…`) o una ruta **externa**
al repo.

`EVI-001`: **error** si el índice es ilegible; **aviso** si `report` apunta a
un archivo de este repo. No versionar el reporte es también `HYG-001` si
entró en git.

---

## 15. Procedimientos

`procedures/*.yaml`. Schema: `schemas/procedures.schema.json`. El `id` por
defecto es el nombre del archivo.

```yaml procedures.schema.json
version: 1
id: lab1-day1
site: lab1
cluster: lab1-apps
phase: day-1
deployment: lab1-apps
steps:
  - id: pre-ntp
    title: Comprobar el NTP del sitio
    prechecks:
      - el endpoint ntp de services responde
  - id: apply-apps
    title: Aplicar el release apps
    components: [apps]
    prechecks:
      - el overlay declara customValues
    postchecks:
      - los pods del release están listos
rollback: revierte el commit del overlay de lab1-apps
```

`steps` tiene al menos un paso, con `id` y `title`. `deployment` es el id de
`deployments/<id>.yaml`. `components` son ids de componentes de ese modelo.
`phase` es una fase canónica o una declarada en ese deployment.

`PROC-001` (error) si el sitio, el clúster, el deployment, la fase o el
componente no existen, o si el YAML no se lee. No escribas un procedimiento
que cita componentes que no están en `deployments/`.

---

## 16. Templates de render nuevos: datos de entrada

Los templates viven en `templates/manifests/<id>/` de ISoT (solo lectura).
Para usarlos, la instancia va en `renders.yaml` del **repo de datos**
([RENDERS.md](RENDERS.md) §5). No copies el `.j2` al repo de datos si te sirve
el incluido.

El `scope` de abajo es el de `template.yaml`. `cluster` exige `cluster` en la
instancia. `site` no lo exige; si la instancia igual pone `cluster`, el
contexto se reduce a ese clúster (devices miembros, `deployment` de ese
clúster). La columna «site/cluster» de
[`templates/manifests/README.md`](../../templates/manifests/README.md) significa
eso, no un segundo valor de `scope`.

Los `params` con valor en `template.yaml` son defaults del template. En la
instancia, sobrescribe un param solo si la fuente lo dice. No copies esos
defaults al inventario como si fueran datos del sitio.

Contexto común (detalle en [RENDERS.md](RENDERS.md) §4): `site`, `devices`,
`cluster`, `cluster.charts[]` (values **efectivo** en `chart['values']`),
`fabric`, `deployment`, `deployments[]`, `params`, `instance`, `item` /
`items`.

| id | scope | versión | Sale de |
| --- | --- | --- | --- |
| `helm-values-effective` | cluster | 1 | `cluster.charts[]` |
| `fleet-managedchart` | cluster | 1 | `cluster.charts[]` + params |
| `gitops-bundle` | cluster | 1 | `deployment.components[]` con `tool: gitops` |
| `ansible-inventory` | site | 1 | `devices`, `site`, `deployments[]` |
| `containerd-registries` | cluster | 1 | `cluster.raw.registries` o `params.mirrors` |
| `storage-class` | cluster | 1 | `params.classes` (no hay campo de inventario) |
| `node-config` | cluster | 1 | `params.batches` + `cluster.nodes` / `cluster.members` |
| `apply-checklist` | site | 1 | `deployment` o `deployments[]` |
| `fabric-switch` | site | 1 | `fabric` (`sites/<s>/fabric/`) |
| `metallb-pools` | cluster | 2 | `cluster.metallb` + params BGP |

Sin `deployments/`, `deployment` es `null`: `gitops-bundle` y
`apply-checklist` escriben una nota y no fallan. `ansible-inventory` omite los
grupos extra.

### `helm-values-effective`

`for_each: cluster.charts`, `where: not item.error`. Por release escribe
`values/{{ item.name }}.yaml` con `item['values']` (el efectivo). No uses
`item.values` (en Jinja es el método del dict).

Campos del chart que salen en el YAML o en `values-strategy.md`: `name`,
`chart`, `version`, `namespace`, `values_strategy`, `replace_keys`,
`values_source` (`ref` \| `inline` \| `missing`), `has_override`, `error`.

Param `skip_unpinned` (default `false`): si es `true`, no escribe el values
de un release sin `version`.

Datos que tienes que haber cargado: el cluster-template (`charts[]`,
`values_ref` o `values_inline`) y los `values_overrides` del clúster. La
estrategia es la de §4.

### `fleet-managedchart`

Un `ManagedChart` por release (`item.name`.yaml) y `managedcharts.yaml` con
todos. Campos del chart: `name`, `chart` (si falta, usa `name`), `repo`
(`spec.repoName`), `version`, `namespace` (`defaultNamespace`; si falta, el
`name`), `values` si `params.inline_values` es true.

Params (defaults del template): `api_version` `fleet.cattle.io/v1alpha1`,
`namespace` `fleet-default`, `cluster_selector`
`{isot.local/cluster: ""}` (el valor vacío se sustituye por `cluster.name`),
`inline_values` `true`. Cambia `api_version`, el namespace o el selector solo
si la fuente lo dice.

### `gitops-bundle`

`for_each` filtra `deployment.components` con `tool: gitops`. El resto de
herramientas no salen aquí. Cada componente alimenta un recurso
Application-like:

| Del componente | Dónde cae |
| --- | --- |
| `id` | `metadata.name` = `<cluster.name>-<id>` |
| `phase`, `owner`, `status` | labels `isot.local/phase`, `owner`, `status` |
| `depends_on` | anotación `isot.local/depends-on` |
| `namespace` | `spec.destination.namespace` (si falta, `default`) |
| `version` | `spec.source.targetRevision` |
| `source` | `spec.source.path` |

`cluster.site` y `cluster.name` van a labels. Params: `api_version`
(`gitops.example.org/v1alpha1`), `kind` (`Application`), `namespace`
(`gitops-system`), `repo_url` (vacío: el template escribe `repoURL: ""` y un
comentario; ponlo en la instancia solo si la fuente da el repo), `revision`
(`main`, se usa como `targetRevision` cuando el componente no tiene
`version`), `auto_sync` (`true` → `syncPolicy.automated: {}`).

### `ansible-inventory`

`scope: site`. Escribe `inventory.yaml` y `group_vars/{all,baremetal,vms}.yaml`.

De cada device (carpeta `network` / `kind: network` queda fuera):

| Campo | Uso |
| --- | --- |
| `kind` | `baremetal` → grupo `baremetal`; `virtual-machines` o `vms` se leen como `vm` → grupo `vms` |
| `hostname` | clave de host |
| `primary_ip` | `ansible_host` (sin prefijo) |
| `site` | `isot_site` |
| `cluster` | `isot_cluster`; con `params.group_by_cluster` (default true), grupo `cluster_<nombre>` (`-` → `_`) |
| `k8s_roles` | `isot_k8s_roles` |
| `role` | con `params.group_by_role` (default true), grupo `role_<rol>` |
| `hypervisor.cluster` | en VMs, `isot_hypervisor_cluster` |
| `model`, `bonds[].name`, `oob` | solo en `group_vars/baremetal.yaml` (modelos, nombres de bond, cuántos tienen OOB; no copia la IP de OOB) |
| `interfaces[].network` | en `group_vars/vms.yaml`, `isot_vm_networks` |

De `site` (el bloque `topology.site`, más el id del catálogo): `dns_servers`,
`ntp_servers` y, si la fuente los trae, `domain`, `dns_search`, `http_proxy`,
`https_proxy`, `no_proxy`. Esas cinco últimas no están en la lista de
propiedades del schema de topología; el schema admite claves extra y el
template las lee. No las inventes.

De `deployments[]`: componentes con `tool: ansible`. Cada nombre en
`groups` se vuelve un grupo del inventario; los `hosts` de esos componentes
son los miembros. Si el grupo no tiene hosts, el grupo queda con `{}`.

Params: `ansible_user` (vacío: no se escribe), `ansible_python_interpreter`
(`/usr/bin/python3`).

### `containerd-registries`

Mirrors, sin credenciales. Origen, en este orden:

1. `cluster.raw.registries.mirrors` si el clúster trae un mapa `registries`.
2. Si no, `params.mirrors` (default `{}`).

El mapa es registro → lista de endpoints (`docker.io: ["https://registry.example.invalid"]`).
`params.ca_files` es registro → ruta de CA **que ya existe en el nodo** (no
metas el PEM en el repo: `HYG-001`). `params.note` (default true) añade el
comentario de que `auth` no se versiona.

Escribe `registries` en el YAML del clúster solo si la fuente lista mirrors.
No pongas usuario, token ni `auth`.

### `storage-class`

No lee StorageClasses del inventario. Cada clase es un elemento de
`params.classes` en la instancia. Sin clases, la salida queda vacía: no
inventes una para «tener algo».

Por elemento: `name`, `provisioner`, `default` (bool → anotación de clase por
defecto), `reclaim_policy`, `volume_binding_mode`, `allow_expansion`,
`parameters` (mapa). Si omites `provisioner`, el template escribe
`kubernetes.io/no-provisioner`; si omites `reclaim_policy`, `Delete`; si
omites `volume_binding_mode`, `Immediate`; si omites `allow_expansion`,
`true`. Esos rellenos son del template, no datos de la fuente: si no conoces
el provisioner, no declares la clase y abre un hueco en la instancia (el
hueco de ingesta va al clúster, §17).

Labels `isot.local/site` y `isot.local/cluster` salen de `cluster`.

### `node-config`

Un CR por elemento de `params.batches`. Params de template: `api_version`
(`config.example.org/v1alpha1`), `kind` (`NodeConfig`), `namespace` (vacío:
no se escribe). Cámbialos solo si la fuente nombra el API.

Por lote: `name`, `status` (etiqueta; no es el `status` de §5 salvo que la
fuente use las mismas palabras), `hosts` (hostnames del inventario),
`selector` (mapa de etiquetas, si no hay `hosts`), `sysctls`, `kernel_args`,
`labels`.

Si hay `hosts`, cada hostname se busca en `cluster.nodes` (campo `k8s_name`,
o el hostname en minúsculas) y se avisa en un comentario si no está en
`cluster.members`. Sin `hosts` ni `selector`, el template pone
`nodeSelector: {}` (todos los nodos). No declares un lote vacío para forzar
eso: omite el lote.

### `apply-checklist`

`scope: site`. Markdown `apply-checklist.md`. Si la instancia trae `cluster`,
usa el `deployment` de ese clúster (o el de sitio si no hay uno por clúster)
y el título incluye el clúster. Sin `cluster`, lista los `deployments[]` del
sitio.

Lee de cada modelo: `id`, `path`, `cluster`, `status`, `description`,
`phase_order`, `ordered[]` (`id`, `status`, `tool`, `version`, `owner`,
`depends_on`, `phase`, `description`), `cycles`, `inputs` / `precedence`
(`id`, `kind`, `path`, `name`).

Params: `show_inputs` (default true), `show_owner` (default true). La versión
vacía de un componente `helm` o `gitops` se imprime como «sin fijar».

### `fabric-switch`

`scope: site`. Un JSON (`fabric-switch.json`, sin cabecera de generado). Si
el sitio tiene `sites/<s>/fabric/`, vuelca el contexto `fabric`:

`site`, `asn` (mapa rol → ASN), `roles[]` (`role`, `asn`, `private`),
`vxlan[]` (`vlan`, `vni`, `name`), `peers[]` (`name`, `remote_asn`,
`peer_ip`, `local_ip`, `private`), `syslog`, `ntp`.

Si no hay carpeta, escribe `{"site": "<id>", "fabric": null}`. No inventes
peers para evitar el null. `params` está vacío: no hay knobs.

### `metallb-pools` (version 2)

`scope: cluster`. Un solo `metallb-pools.yaml`. Por cada
`cluster.metallb.pools[]`:

| Campo del pool | Uso |
| --- | --- |
| `name` | `metadata.name` del `IPAddressPool` y del anuncio |
| `addresses` | `spec.addresses` |
| `auto_assign` o `autoAssign` | `spec.autoAssign` (si falta, `true`) |
| `l2_interfaces` | `spec.interfaces` del `L2Advertisement`, solo en modo L2 y si la lista no está vacía |

`cluster.metallb.mode`: si es `BGP` (comparación en mayúsculas), el anuncio es
`BGPAdvertisement`; si falta o es otra cosa, `L2Advertisement`. No pongas
`mode: L2` si la fuente no lo dice: omitirlo ya produce L2.

Params, solo se escriben en BGP si tienen valor: `namespace` (default
`metallb-system`), `bgp_aggregation_length` (default null), `bgp_communities`
(default `[]`), `bgp_local_pref` (default null; `0` sí se escribe porque no es
`none`).

Los pools y las VIP siguen el modelo de [INGEST.md](INGEST.md) §1.6
(`metallb.pools`, `metallb.vips`). `mode`, `auto_assign` y `l2_interfaces` son
claves extra que el schema del clúster acepta y este template lee.

---

## 17. Si falta un dato

Regla de [INGEST.md](INGEST.md) §3.1, aplicada a estos bloques:

- La fuente no menciona el bloque → no crees el archivo y no abras hueco.
- La fuente lo menciona y el valor está (`?`, vacío, «pendiente») → omite la
  clave, o `""` / `null` si el schema lo admite, y registra el hueco.
- `status`, `values_strategy`, `replace_keys` y `owner`: si la fuente no los
  dice, omite la clave (el default del código). No abras hueco por eso, salvo
  que la fuente diga explícitamente que está pendiente.
- Versión de un componente `helm`/`gitops`, ASN, VNI, endpoint, mirror,
  provisioner: si el componente existe en la fuente y el valor no, omite el
  campo y abre hueco. No escribas `latest` ni un valor típico.
- Insumo de `artifacts:`: si la fuente nombra el certificado y no da
  `expires_on`, declara el insumo, omite la fecha y abre hueco en
  `cluster:<sitio>/<nombre>` con `field` tipo
  `sites/<sitio>/clusters/<nombre>.yaml#artifacts[rke2-server-ca].expires_on`.
  No inventes una fecha ni copies el PEM.
- `components[].files`: si la fuente nombra el paso y no el archivo, omite
  `files`. No inventes una ruta.
- Dos fuentes no coinciden (syslog de hardening ≠ `services.syslog`, por
  ejemplo) → no elijas; `kind: conflict`, `status: needs-human`, ≥2
  `candidates`.

`_ingest/gaps.yaml` solo admite estas entidades (`isot/ingest.py`):

| Entidad | Clave |
| --- | --- |
| sitio | `site:<sitio>` |
| address space | `address_space:<id>` |
| template | `template:<nombre>` o `template:<sitio>/<nombre>` |
| device | `device:<sitio>/<HOSTNAME>` |
| clúster | `cluster:<sitio>/<cluster_name>` |
| subred | `subnet:<sitio>/<name>` |
| VLAN | `vlan:<sitio>/<id>` |

No existen `layer:`, `deployment:`, `fabric:`, `evidence:` ni `procedure:`.
Cuelga el hueco de la entidad que sí existe y pon la ruta en `field`:

- capa, fabric, hardening, clone o evidencia de un sitio → `site:<id>`;
- deployment, values, `artifacts` o procedimiento de un clúster → `cluster:<sitio>/<nombre>`;
- chart → `template:<nombre>` o `template:<sitio>/<nombre>`.

`ING-REF-001` (aviso) exige que esa entidad exista. Resume el hueco en una
línea de `topology.gaps` ([INGEST.md](INGEST.md) §3.1).

```yaml ingest-gaps.schema.json
version: 1
gaps:
  - id: GAP-010
    entity: cluster:lab1/lab1-apps
    field: deployments/lab1-apps.yaml#components[apps].version
    kind: unknown
    status: open
    detail: "El runbook nombra el release apps y no fija versión."
    sources: [{source: notas, file: runbook.md, locator: "sección apps"}]
  - id: GAP-011
    entity: site:lab1
    field: sites/lab1/fabric/index.yaml#peers[0].local_ip
    kind: unknown
    status: open
    detail: "El peer upstream-a no trae IP local."
    sources: [{source: notas, file: fabric.md, locator: "línea 4"}]
```

---

## 18. Verificación

En el repo de datos, después de escribir YAML e índices. Sustituye `R`.

```bash
isot validate --repo R --schemas          # o: python -m isot.validator --repo R --schemas
isot index --repo R
isot index --check --repo R
isot xref --repo R
isot drift --repo R
isot deployments --repo R
isot ingest check --repo R                # solo _ingest/
```

`isot leakcheck` (sin `--repo`) revisa el **repo de ISoT**, no el de datos.
En un repo de datos de una organización los nombres reales están permitidos
([INGEST.md](INGEST.md) §2). `isot leakcheck --repo R` solo aplica si ese árbol
debe cumplir los mismos patrones prohibidos (el ejemplo público de ISoT sí).

| Comando | 0 | 1 | 2 |
| --- | --- | --- | --- |
| `isot validate --repo R --schemas` | sin errores (los avisos no fallan) | hay errores, o avisos con `--strict` | repo ilegible o falta `jsonschema` |
| `isot index --repo R` | índices escritos o ya al día | un repo de `--all` no se pudo leer | no resuelve el repo |
| `isot index --check --repo R` | índices iguales a los que generaría | desactualizados (`IDX-001` en el validador) | no resuelve el repo |
| `isot xref --repo R` | capas alineadas con el inventario | desfases o error de lectura | no resuelve el repo |
| `isot xref --repo A --against B` | sin diferencias entre los dos repos | hay diferencias | `B` no es un id ni una carpeta |
| `isot drift --repo R` | nada `drifted` y las capturas coinciden | hay `drifted`, la captura difiere, o error de lectura | no resuelve el repo |
| `isot deployments --repo R` | el modelo se lee (o no hay carpeta) | `errors` de formato en el informe | no resuelve el repo |
| `isot leakcheck` | sin patrones prohibidos | hay hits | el directorio no existe o el patrón no se lee |

Interpretación: el objetivo de una ingesta es `validate` en 0 e `index --check`
en 0. `xref` / `drift` en 1 significa «hay un desfase que una persona tiene
que ver», no «borra hasta que salga 0». Los avisos `DEP-003`, `K8S-VAL-001`,
`LIFE-001`, `FAB-003`, `HARD-001`, `CLONE-001`, `EVI-001` no cambian el exit
de `validate`. Los avisos `ART-001` y `ART-002` tampoco. Los errores
`DEP-001`, `DEP-002`, `FAB-001`, `FAB-002`, `PROC-001`, `HYG-001`,
`INV-SCH-001` sí.

En el repo de ISoT, antes de dar por buena una guía o un ejemplo:

```bash
python -m isot.schemas --check
python -m isot.leakcheck
python -m isot.validator --repo examples/demo-repo
python -m isot.validator --repo examples/three-layer-repo
```
