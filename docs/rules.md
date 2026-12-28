# Reglas de control (ISoT)

El motor vive en `isot/rules/`. Cada regla tiene un **id estable**, severidad
por defecto, entidad y recomendación. `python -m isot.validator` las evalúa
sobre un repositorio de datos (`--repo DIR`, `--repo-id ID` de `isot.yaml`, o `--all` para todos los configurados); sale distinto de 0 **solo si hay errores**. `--strict`
también falla por warnings. `--format json` imprime el payload.

Overrides en YAML de clúster, device o `sites/<id>/topology/index.yaml`:

```yaml
rule_overrides:
  - id: K8S-CP-001
    severity: info   # error | warning | info | off
    reason: "lab de una sola VM"
```

Sin `reason` el override **se ignora** y aparece `RULE-OVR-001`.

En GITHUB_ACTIONS el validador emite annotations (`::warning` / `::notice`).

## Hallazgos por sitio

Cada hallazgo pertenece a un sitio (`site`) o es global (`site: null`).

- **Templates.** Un hallazgo sobre un template (p. ej. `K8S-VER-003`,
  `INV-HELM-001`) se replica en cada clúster que usa ese template: la copia
  lleva `site` y `cluster` del clúster, `graph_id` del nodo del clúster y
  `source_template` con el origen (`global/<nombre>` o `<sitio>/<nombre>`).
  Un template que ningún clúster usa queda global (o en su sitio, si es un
  template de sitio). Así un template usado en dos sitios cuenta en ambos.
- **Overrides.** Un `rule_overrides` en el clúster también aplica a los
  hallazgos de template atribuidos a ese clúster (silenciar en un sitio no
  silencia el otro).

API:

- `GET /api/findings?site=<id>[&ref=<ref>]`: solo hallazgos con
  `site == <id>` (sin globales). Ids de sitio en minúsculas.
- `GET /api/findings` (vista global): todos, más `by_site`
  (`{site: {error, warning, info, total}}`, incluye sitios en cero) y
  `global` (no atribuibles a un sitio). `counts.total` =
  Σ `by_site[*].total` + `global.total`.
- `GET /api/findings?base=&head=[&site=]`: `base` y `head` con el mismo
  formato, `added` / `resolved` acotados al sitio, `added_counts`,
  `resolved_counts`, `added_by_site` y `resolved_by_site`.

Wizards: la vista previa y el guardado comparan el inventario antes y después
y solo **bloquean por errores nuevos del sitio del wizard** o nuevos sin
sitio atribuible. Errores previos o de otros sitios no bloquean. Los
warnings nuevos del sitio piden confirmar con «Acepto N aviso(s) nuevo(s)»,
junto a Confirmar.

UI: dentro de un sitio la campana y el panel muestran solo ese sitio; en la
vista global el panel agrupa por sitio (más «Global / plantillas») y cada
nodo de sitio del mapa lleva sus contadores.

## Remediación

Cada hallazgo trae `remediation` (en `/api/findings` y en `--format json`),
una acción legible por máquina:

```yaml
# Se corrige agregando componentes → wizard «Agregar device»
remediation:
  kind: add_device
  site: site2
  cluster: site2-edge        # null para equipos de red
  role: edge-server          # rol existente del clúster
  device_kind: baremetal     # baremetal | vm | network
  count: 1                   # cuántos faltan
  reason: "site2-edge: 2 → 3 control planes (quórum etcd impar)"
  label: "Agregar 1 control plane"
  followup: "..."            # opcional: paso manual posterior

# No se corrige agregando algo → navegar a la entidad
remediation:
  kind: open_entity
  target: template           # cluster | template | values | device | site
  site: global
  name: rke2-rancher-hybrid-calico
  label: "Abrir template rke2-rancher-hybrid-calico"
```

| Regla | Acción |
| --- | --- |
| K8S-CP-001 | `add_device`: control planes con el rol de los CP del clúster hasta 3 (o +1 si es par ≤ 6). Más de 7 → `open_entity`. |
| K8S-WK-001 | `add_device`: workers hasta el mínimo (2, o 3 con Ceph/Longhorn). Rol de los workers puros, si no de los CP+worker; sin workers, rol `worker` (patrón por convenio del allocator) con el tipo de device de los CP. |
| K8S-ST-001 | `add_device`: nodos (rol de los workers) hasta igualar las réplicas. |
| K8S-CP-002 (mismo par de leafs) | `add_device` de un leaf (`device_kind: network`, rol de los leafs actuales) + `followup`: reconectar un control plane o hacer dual-home. El leaf nace sin servidores, con IP de gestión y loopback nuevas. |
| K8S-CP-002 (mismo hypervisor), K8S-VER-*, K8S-NET-001, K8S-LB-001, K8S-NAD-001, K8S-NAD-002, K8S-TPL-001 | `open_entity` del clúster. |
| K8S-CNI-001, K8S-VAL-001, K8S-KEEP-001, DRIFT-OBS-001 | `open_entity` con `target: values` (el arreglo vive en los values del clúster). |
| DEP-001 … DEP-004, LIFE-001, ART-001, ART-002 | `open_entity` del clúster (o del sitio si el hallazgo no tiene clúster). El modelo, el `status` y los `artifacts` se editan en el YAML. |
| XREF-001 | `open_entity` del sitio (o del clúster si la capa declara uno). La capa se corrige fuera de ISoT. |
| FAB-001 … FAB-003, HARD-001, CLONE-001, EVI-001 | `open_entity` del sitio. El YAML (`fabric/`, `hardening/vars.yaml`, el grupo heredado, `evidence/index.yaml`) se edita en el repo de datos. |
| HYG-001 | sin entidad de sitio: hay que sacar el archivo del índice de git. |
| PROC-001 | `open_entity` del clúster (o del sitio). El procedimiento se edita en `procedures/`. |
| K8S-VER-003, INV-HELM-001 (templates) | `open_entity` del template. |
| INV-* de device / sitio | `open_entity` del device o del sitio. |

En la UI cada tarjeta del panel muestra **Corregir · …** (`add_device`) o
**Abrir …** (`open_entity`). «Corregir» entra en Editar con el wizard
«Agregar device» precargado (sitio, clúster, rol, tipo y cantidad; el
direccionamiento lo asigna el allocator), una barra de estado con el
hallazgo y la vista previa automática. El preview manda `fix` (id, sitio, entidad y
clúster del hallazgo) y la respuesta trae `findings.fix`:
`{resolved, remaining, also_resolves}`, comparando el estado antes/después
por identidad (sin el mensaje). La barra de estado (una línea) muestra
«Corrigiendo K8S-CP-001 · site2-edge · Propuesta: +1 control plane (2→3) |
✔ Resuelve CP-001, WK-001 | ⚠ 1 aviso nuevo»; clic en **detalles** despliega
el mensaje, la propuesta, el `followup` y los hallazgos nuevos. Sin modo edición el botón queda
deshabilitado con un tooltip. El borrador (incluida la corrección) se
conserva al salir de Editar y al recargar.

## Catálogo

| id | sev | Qué revisa | Cómo silenciarla |
| --- | --- | --- | --- |
| K8S-CP-001 | warning | Control plane &lt;3 (sin quórum etcd), par (2/4/6) o &gt;7. Exento hosted/etcd externo. | `rule_overrides` en el clúster |
| K8S-CP-002 | error / warning | VMs de CP en el mismo hypervisor (error). Todos los CP en el mismo par de leafs (warning). | override por clúster |
| K8S-NET-001 | error / info | `pod_cidr`/`service_cidr` solapan entre sí, con nodos, otros clústeres o DCI. Desconocido → info. | override o documenta CIDRs |
| K8S-LB-001 | error | Pool MetalLB y VIP del API fuera de subred o chocan con device/gateway/VRRP. | override o recorta el pool |
| K8S-CNI-001 | warning | MTU CNI &gt; MTU interfaz − overhead (VXLAN 50, IPIP 20, nativo 0). | override o baja `cniConfig.mtu` |
| K8S-NAD-001 | error | NAD con VLAN ausente en topología o no presente en bond/interfaz de los nodos. | override o alinea VLAN |
| K8S-NAD-002 | warning | VLAN del NAD no permitida en el trunk (`allowed_vlans` / `trunk_vlans` / `vlans`) de los leafs a los que llegan los nodos del clúster (VMs: vía su hypervisor). Leafs sin lista de VLANs no se evalúan. | override o agrega la VLAN al trunk |
| K8S-WK-001 | warning | &lt;2 workers; &lt;3 si hay Ceph/Longhorn. | override en clúster o sitio |
| K8S-ST-001 | error | Réplicas Longhorn/Ceph (values o ficha) &gt; nodos elegibles. | override o baja réplicas |
| K8S-VER-001 | warning | Kubernetes EOL (`isot/rules/k8s_eol.yaml`, fácil de actualizar). | override o upgrade |
| K8S-VER-002 | warning | Desfase de más de una minor template vs clúster. | override o alinea versiones |
| K8S-VER-003 | warning | Charts del template sin `version` fijada. | override o fija `charts[].version` |
| K8S-VAL-001 | warning | Un override con `values_strategy: replace` (o un bloque de `replace_keys`, p. ej. `customValues`) omite claves hermanas que sí están en los defaults del chart: se pierden en el values efectivo. | override, repite las claves hermanas o pasa a `values_strategy: merge` |
| K8S-KEEP-001 | warning | Un recurso con `helm.sh/resource-policy: keep` queda deshabilitado o borrado en el YAML (bloque de values con `enabled: false`, manifiesto `suspend`/`paused` de una capa `k8s` o de la salida de renders): Helm no lo borra y el objeto queda huérfano en el clúster. | override en el clúster, o planifica la limpieza manual (o quita la anotación antes de apagarlo) |
| K8S-TPL-001 | info | Clúster sin `template_ref`. | override o enlaza template |
| XREF-001 | warning | Una capa de `layers.yaml` usa una IP fuera de las subredes conocidas, un CIDR o VLAN inexistente, un hostname desconocido o un endpoint de syslog/NTP/DNS distinto del canónico (`topology.services`); también si el mismo endpoint tiene valores distintos entre capas. Incluye los errores de formato de `layers.yaml`. | override en el sitio, o alinea la capa (o el inventario) |
| DRIFT-OBS-001 | warning | Una captura de estado observado (`observed:` en `layers.yaml` o `observed/<sitio>/<clúster>/<release>.yaml`) difiere del overlay declarado: hay ediciones hechas fuera de git. | lleva el cambio al overlay o borra la captura |
| DEP-001 | error / warning | El modelo de despliegue (`deployments/<sitio\|clúster>.yaml`) cita algo que no existe: sitio, clúster, fase, componente de `depends_on` o release del cluster-template; también los errores de formato del archivo. Warning si un componente depende de otro de una fase posterior. | override en el clúster, o corrige la referencia |
| DEP-002 | error | Ciclo de dependencias entre componentes (o entre fases) del modelo de despliegue: no hay orden de aplicación posible. | quita un `depends_on` o mueve el componente de fase |
| DEP-003 | warning | Componente `helm`/`gitops` sin `version` fijada o con una que no fija nada (`latest`, `main`, `stable`…). | override o fija `version` |
| DEP-004 | warning | Entrada externa que no existe (`inputs` sin declarar, archivo ausente, `ci-var` sin `name`) o precedencia ambigua (`precedence` repetida o sin declarar). | declara la entrada con su `path`/`name` y un `precedence` distinto |
| ART-001 | warning | Un insumo de `artifacts:` del clúster (certificado, CA, kubeconfig, token, licencia) no declara `expires_on`, ya caducó, entra en `renew_before_days`, o el bloque es ilegible (`id`/`kind` inválido, fecha mal formada, id duplicado). | actualiza la fecha tras renovar; declara `expires_on` si falta; el PEM no se versiona |
| ART-002 | warning | Un insumo cita `used_by` de un componente que no está en `deployments/` de ese clúster (o el clúster no tiene deployment), o `components[].files` apunta a un archivo que no existe en el repo. | alinea el id o la ruta; no inventes el componente |
| LIFE-001 | warning | Higiene del ciclo de vida: `status: draft` con más de 90 días (fecha del último commit del archivo), `status: template` o `*-TEMPLATE.*` que nadie usa, `status: deprecated` todavía referenciado, o carpeta junto a las capas que `layers.yaml` no declara. | pasa el borrador a `active`, borra lo que no se usa, saca las referencias a lo deprecated o declara la carpeta |
| FAB-001 | error | El fabric (`sites/<sitio>/fabric/`) declara un VNI duplicado o un YAML ilegible. | un VNI por mapeo, o corrige el archivo |
| FAB-002 | error | Un mapeo VXLAN/VNI cita una VLAN que no está en la topología del sitio. | agrega la VLAN o corrige el mapeo |
| FAB-003 | warning | Un ASN de rol (privado por defecto) o un peer con `private: true` está fuera del rango privado RFC 6996 (64512-65534 o 4200000000-4294967294). | usa un ASN privado, o `private: false` si es público a propósito |
| HARD-001 | warning / error | `sites/<sitio>/hardening/vars.yaml` (o un `vars.yaml` de una capa `ansible-vars`) tiene syslog o NTP distintos de `topology.services`. Error si el archivo es ilegible o `mode` no es `audit` \| `remediate`. Sin canónico en la topología no se inventa nada. | alinea los endpoints; no pongas secretos en esas vars |
| HYG-001 | error | `git ls-files` del repo de datos incluye backups (`*.bak`, `*.orig`, `backups/`), evidencias o reportes (`evidence/` salvo `index.yaml`, `reports/`, `*.html`), cachés o material criptográfico (`*.key`, `*.crt`, `*.csr`, `*.p12`, `*.pem`, `kubeconfig*`). | quítalo de git; `isot init --scaffold` ya trae el `.gitignore` |
| CLONE-001 | warning | Un sitio conserva un id, grupo, repo o prefijo de hostname de otro sitio o de `cloned_from` (`sites/<sitio>/clone.yaml` o `topology.site.cloned_from`). `connected_to` y `dci_peer` no cuentan. | renombra lo heredado antes de dejar el clon |
| EVI-001 | warning / error | `evidence/index.yaml` es ilegible (error) o un `report` apunta a un archivo de este repo (warning): la evidencia no se versiona. | URL o ruta externa; en git solo el puntero |
| PROC-001 | error | `procedures/*.yaml` cita un sitio, clúster, fase o componente de `deployments/` que no existe, o el archivo es ilegible. | alinea el procedimiento con el modelo de despliegue |
| INV-IP-001 | error | IPs duplicadas (sitio o address_space). | no silenciar salvo anycast documentado |
| INV-HOST-001 | error | Hostname duplicado en un sitio. | — |
| INV-PORT-001 | error | Puerto duplicado en un peer. | — |
| INV-REF-001 | error | `cluster_ref` / `connected_to` / `template_ref` / nodos rotos. | — |
| INV-HELM-001 | error | `values_ref` inválido, chart duplicado, override a release inexistente. | — |
| INV-CAB-001 | warning | Device no cumple `connection_rules`. | override o corrige el cableado |
| RULE-OVR-001 | warning | Override sin `reason` o severity inválida (se ignora). | añade `reason` |
| INV-SCH-001 | error | YAML que no cumple `schemas/*.schema.json`. Solo con `isot validate --schemas`. | — (corrige el campo) |
| ING-FMT-001 | error | `_ingest/state.yaml`, `gaps.yaml` o `provenance.yaml` con formato inválido (warning: YAML desconocido en `_ingest/`). | — |
| ING-REF-001 | warning | `_ingest/` cita una entidad o una fuente que no existe. | corrige la clave `<tipo>:<sitio>/<nombre>` |
| ING-GAP-001 | info / warning | Hueco abierto (info) o pendiente de una persona (`needs-human`, warning) en `_ingest/gaps.yaml`. | resuelve el hueco (`status: resolved` + `resolution`) |
| ING-SEC-001 | error | Posible secreto (password, community, token, clave privada) en el repo de datos. | — (quítalo; usa `${VAR}`, `<secreto>`, `vault:`) |
| IDX-001 | warning | El índice commiteado (`sites/_sites_index.json`, `_device_index.json`, `_cluster_index.json`, `_template_index.json`, `_artifacts_index.json`, `_index_manifest.json`) falta o no refleja los archivos del repo. La web lo recalcula en memoria (más lento) y el CI (`isot index --check`) falla. | `isot index` (o «Regenerar índice» en la web; el commit de «Cambios» lo regenera e incluye solo) y confirma el índice en el mismo commit |
| REN-001 | error | Instancia de render que no se puede generar: template inexistente, `template.yaml` inválido, variable indefinida (StrictUndefined), error de sintaxis Jinja, ruta de salida inválida o `renders.yaml` mal formado. El mensaje trae archivo:línea. | corrige el template o la instancia (Renders → Plantillas) |
| REN-002 | warning | La salida de un render parece contener un secreto (password, token, community, clave privada). | usa una referencia (`${VAR}`, `<secreto>`, `vault:`) |

Las reglas `ING-*` y el formato de `_ingest/` se describen en
[docs/llm/INGEST.md](llm/INGEST.md); las `REN-*` y el formato de los renders en
[docs/renders/GUIDE.md](renders/GUIDE.md) y [docs/llm/RENDERS.md](llm/RENDERS.md).
`XREF-001`, `DRIFT-OBS-001`, `layers.yaml` y las estrategias `merge`/`replace`
de values están en [docs/llm/RENDERS.md](llm/RENDERS.md) §9; el modelo de
despliegue (`deployments/`, `DEP-*`), `K8S-KEEP-001` y el ciclo de vida
(`status`, `LIFE-001`) en §10. El fabric (`FAB-*`), el hardening
(`HARD-001`), la higiene (`HYG-001`), el clonado (`CLONE-001`), las evidencias
(`EVI-001`) y los procedimientos (`PROC-001`) están en §12.
