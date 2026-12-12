# Templates de render genéricos (bundled)

Templates de **render** que trae ISoT: genéricos y de solo lectura. Para
personalizarlos, usa **Renders → Plantillas → Clonar al repo de datos**: la copia
queda en `manifest-templates/<id>/` del repositorio de datos (en una rama
`wizard/…`) y desde ahí la editas en la web.

| id | scope | salida |
|----|-------|--------|
| `netplan-node` | site/cluster | un netplan por nodo (`per_item`) **y** uno combinado (`single`, multi-documento) |
| `netplan-per-interface` | site/cluster | un archivo por interfaz VLAN de cada nodo (`per_item` con `explode`) |
| `multus-nad` | cluster | `NetworkAttachmentDefinition` de los NADs del clúster |
| `metallb-pools` | cluster | `IPAddressPool` + `L2Advertisement` (modo L2) o `BGPAdvertisement` (modo BGP) |
| `core-namespaces` | cluster | `Namespace` de los namespaces del clúster |
| `helm-values-effective` | cluster | values **efectivo** por release (merge/replace ya resuelto) + tabla de estrategias |
| `fleet-managedchart` | cluster | `ManagedChart` (Fleet) por release del cluster-template |
| `gitops-bundle` | cluster | recurso `Application`-like por componente `tool: gitops` de `deployments/` |
| `ansible-inventory` | site | `inventory.yaml` separado en baremetal/vms + `group_vars/` |
| `containerd-registries` | cluster | `registries.yaml` de containerd (mirrors, sin credenciales) |
| `storage-class` | cluster | `StorageClass` por clase declarada en `params.classes` |
| `node-config` | cluster | CR de ajuste de nodos por lote/canario (`params.batches`) |
| `apply-checklist` | site/cluster | checklist Markdown del orden de aplicación de `deployments/` |
| `fabric-switch` | site | JSON genérico de aprovisionamiento del fabric (`sites/<sitio>/fabric/`; `null` si no hay) |

`site/cluster` en esta tabla no es un `scope` del schema: el `template.yaml`
declara `scope: site` y la instancia puede fijar `cluster`. Entonces `devices`
son los miembros de ese clúster y `deployment` es el de ese clúster (o el del
sitio si no hay uno por clúster). Igual en `netplan-node`, `netplan-per-interface` y `apply-checklist`.

`gitops-bundle`, `apply-checklist` y los grupos extra de `ansible-inventory` leen el
**modelo de despliegue** (`deployments/<sitio|clúster>.yaml`): sin esa carpeta,
`deployment` es `null` y el render sale vacío con una nota, no falla.

Qué campo del inventario o de `params` alimenta cada template nuevo (incluido
`metallb-pools` v2, que escribe `BGPAdvertisement` si `cluster.metallb.mode`
es `BGP`): [docs/llm/DATA_MODEL.md](../../docs/llm/DATA_MODEL.md) §16 y la
tabla de [docs/llm/RENDERS.md](../../docs/llm/RENDERS.md) §13.

Formato: [docs/renders/GUIDE.md](../../docs/renders/GUIDE.md) (personas) y
[docs/llm/RENDERS.md](../../docs/llm/RENDERS.md) (LLM).
