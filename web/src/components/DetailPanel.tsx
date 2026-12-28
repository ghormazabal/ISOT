import type {
  ClusterDetail,
  DeploymentFicha,
  DeviceDetail,
  DiffEntity,
  ProcedureFicha,
  Selection,
  SiteFicha,
  SiteIndexEntry,
  SiteVip,
  TemplateDetail,
  ValuesDiff,
} from "../types";
import type { ReactNode } from "react";

import { artifactStateLabel, componentsByPhase, dashList, hostsOnVlan, serviceEntries, vipSubnetLabel } from "../ficha";
import { findDeployComponent } from "../deployGraph";
import { formatValue } from "./ValuesTree";

type Props = {
  selection: Selection | null;
  sites: SiteIndexEntry[];
  device: DeviceDetail | null;
  cluster: ClusterDetail | null;
  template: TemplateDetail | null;
  valuesDiff?: ValuesDiff | null;
  componentId?: string | null;
  ficha?: SiteFicha | null;
  focusVlan?: number | null;
  loading: boolean;
  error: string | null;
  onOpenDevice: (site: string, hostname: string) => void;
  onOpenCluster: (site: string, name: string) => void;
  onOpenTemplate: (site: string, name: string) => void;
  onOpenSite: (id: string) => void;
  onFocusVlan?: (vlan: number | null) => void;
  onShowExplorer?: () => void;
  onShowDiff?: () => void;
  onShowRelease?: (release: string, cluster?: string | null) => void;
  onSelectComponent?: (id: string | null) => void;
  diffEntity?: DiffEntity | null;
  onSelectDiffEntity?: (id: string) => void;
  /** Abre el diff del archivo YAML de la entidad (pestaña Archivos de Comparar). */
  onShowFileDiff?: (path: string) => void;
  /** Vista «Conexión» de una arista seleccionada; reemplaza al resto del detalle. */
  linkView?: ReactNode;
};

function dash(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function splitUsedBy(value: string): { site: string; name: string } {
  const idx = value.indexOf("/");
  if (idx === -1) return { site: "", name: value };
  return { site: value.slice(0, idx), name: value.slice(idx + 1) };
}

export function DetailPanel({
  selection,
  sites,
  device,
  cluster,
  template,
  valuesDiff = null,
  componentId = null,
  ficha = null,
  focusVlan = null,
  loading,
  error,
  onOpenDevice,
  onOpenCluster,
  onOpenTemplate,
  onOpenSite,
  onFocusVlan,
  onShowExplorer,
  onShowDiff,
  onShowRelease,
  onSelectComponent,
  diffEntity = null,
  onShowFileDiff,
  onSelectDiffEntity,
  linkView = null,
}: Props) {
  const selectedSite = selection?.type === "site" ? sites.find((item) => item.id === selection.id) : null;
  return (
    <section className="detail">
      <header>
        <h2>Detalle</h2>
        <p>{linkView ? "Arista seleccionada · Esc para cerrar" : diffEntity ? "Diff entre refs (base → head)" : "YAML cargado bajo demanda"}</p>
      </header>
      {linkView}
      {linkView ? null : (
        <>
      {loading ? <p className="muted">Cargando…</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {!selection && !diffEntity && !loading ? (
        <p className="placeholder">
          Selecciona un sitio, dispositivo, clúster o template. El índice ya está en memoria; el YAML se
          pedirá ahora.
        </p>
      ) : null}
      {diffEntity ? <DiffEntityBody entity={diffEntity} onSelectChild={onSelectDiffEntity} onShowFile={onShowFileDiff} /> : null}
      {!diffEntity && selectedSite ? (
        <SiteBody
          site={selectedSite}
          ficha={ficha}
          focusVlan={focusVlan}
          onOpenSite={onOpenSite}
          onOpenCluster={onOpenCluster}
          onOpenDevice={onOpenDevice}
          onFocusVlan={onFocusVlan}
          onShowRelease={onShowRelease}
        />
      ) : null}
      {!diffEntity && selection?.type === "device" && device ? (
        <DeviceBody
          device={device}
          onOpenDevice={onOpenDevice}
          onOpenCluster={onOpenCluster}
        />
      ) : null}
      {!diffEntity && selection?.type === "cluster" && cluster && componentId ? (
        <ComponentBody
          cluster={cluster}
          componentId={componentId}
          charts={template?.charts ?? []}
          valuesDiff={valuesDiff}
          onOpenDevice={onOpenDevice}
          onShowDiff={onShowDiff}
          onShowRelease={onShowRelease}
          onClear={() => onSelectComponent?.(null)}
        />
      ) : null}
      {!diffEntity && selection?.type === "cluster" && cluster && !componentId ? (
        <ClusterBody
          cluster={cluster}
          ficha={ficha}
          focusVlan={focusVlan}
          onOpenDevice={onOpenDevice}
          onOpenTemplate={onOpenTemplate}
          onOpenSite={onOpenSite}
          onFocusVlan={onFocusVlan}
          onShowDiff={onShowDiff}
          onShowRelease={onShowRelease}
          onSelectComponent={onSelectComponent}
        />
      ) : null}
      {!diffEntity && selection?.type === "template" && template ? (
        <TemplateBody template={template} onOpenCluster={onOpenCluster} onShowExplorer={onShowExplorer} />
      ) : null}
        </>
      )}
    </section>
  );
}

function SiteBody({
  site,
  ficha,
  focusVlan,
  onOpenSite,
  onOpenCluster,
  onOpenDevice,
  onFocusVlan,
  onShowRelease,
}: {
  site: SiteIndexEntry;
  ficha: SiteFicha | null;
  focusVlan: number | null;
  onOpenSite: (id: string) => void;
  onOpenCluster: (site: string, name: string) => void;
  onOpenDevice: (site: string, hostname: string) => void;
  onFocusVlan?: (vlan: number | null) => void;
  onShowRelease?: (release: string, cluster?: string | null) => void;
}) {
  const services = serviceEntries(ficha?.services);
  const focusedHosts = hostsOnVlan(ficha, focusVlan);
  return (
    <div>
      <h1>{site.name}</h1>
      <p className="mono muted">{site.path}</p>
      <dl className="facts">
        <div>
          <dt>Id</dt>
          <dd className="mono">{site.id}</dd>
        </div>
        <div>
          <dt>Equipos</dt>
          <dd>{site.device_count}</dd>
        </div>
        <div>
          <dt>Clústeres</dt>
          <dd>{site.cluster_count}</dd>
        </div>
        <div>
          <dt>Espacios</dt>
          <dd>{site.address_spaces.length ? site.address_spaces.join(", ") : "—"}</dd>
        </div>
        {ficha?.hardening ? (
          <div>
            <dt>Hardening</dt>
            <dd>{ficha.hardening.mode || "—"}</dd>
          </div>
        ) : null}
      </dl>
      <p>{site.description || "—"}</p>
      {services.length > 0 ? (
        <>
          <h3>Servicios</h3>
          <dl className="facts">
            {services.map((item) => (
              <div key={item.key}>
                <dt>{item.key}</dt>
                <dd className="mono">{item.value}</dd>
              </div>
            ))}
          </dl>
        </>
      ) : null}
      {ficha?.clusters.length ? (
        <>
          <h3>Clústeres</h3>
          <ul className="member-list">
            {ficha.clusters.map((cluster) => (
              <li key={cluster.name}>
                <button type="button" className="text-link" onClick={() => onOpenCluster(site.id, cluster.name)}>
                  {cluster.name}
                </button>
                <span className="muted">
                  {" "}
                  · {cluster.kind || "—"}
                  {cluster.status ? ` · ${cluster.status}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <VipTable
        vips={ficha?.vips ?? []}
        onOpenCluster={(name) => onOpenCluster(site.id, name)}
        onFocusVlan={onFocusVlan}
      />
      <SubnetTable
        subnets={ficha?.subnets ?? []}
        focusVlan={focusVlan}
        onFocusVlan={onFocusVlan}
      />
      {focusVlan != null ? (
        <>
          <h3>Hosts en VLAN {focusVlan}</h3>
          {focusedHosts.length === 0 ? (
            <p className="muted">ningún host declara IP en esta VLAN</p>
          ) : (
            <ul className="member-list">
              {focusedHosts.map((host) => (
                <li key={`${host.hostname}-${host.interface}-${host.ip}`}>
                  <button type="button" className="text-link" onClick={() => onOpenDevice(site.id, host.hostname)}>
                    {host.hostname}
                  </button>
                  <span className="mono muted">
                    {" "}
                    · {host.interface} · {host.ip}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      ) : null}
      {ficha?.fabric ? (
        <>
          <h3>Fabric</h3>
          <p className="muted">
            ASN {ficha.fabric.asn ? Object.entries(ficha.fabric.asn).map(([role, asn]) => `${role} ${asn}`).join(" · ") : "—"}
          </p>
          <p className="muted">
            VXLAN {ficha.fabric.vxlan?.length ?? 0} · peers {ficha.fabric.peers?.length ?? 0} · NTP {dashList(ficha.fabric.ntp)}
          </p>
        </>
      ) : null}
      <DeploymentBlocks
        deployments={ficha?.deployments ?? []}
        procedures={ficha?.procedures ?? []}
        onOpenCluster={(name) => onOpenCluster(site.id, name)}
        onShowRelease={onShowRelease}
        onOpenDevice={(hostname) => onOpenDevice(site.id, hostname)}
      />
      <EvidenceList runs={ficha?.evidence ?? []} />
      {ficha?.gaps.length ? (
        <>
          <h3>Huecos</h3>
          <ul className="member-list">
            {ficha.gaps.map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        </>
      ) : null}
      <h3>Enlaces entre sitios</h3>
      {site.inter_site_links.length === 0 ? (
        <p className="muted">ninguno documentado</p>
      ) : (
        <ul className="member-list">
          {site.inter_site_links.map((link) => (
            <li key={`${link.device}-${link.peer_site}-${link.peer_device}`}>
              <span className="mono">{link.device}</span> →{" "}
              <button type="button" className="text-link" onClick={() => onOpenSite(link.peer_site)}>
                {link.peer_site}/{link.peer_device}
              </button>
              {link.vlan != null ? <span className="muted"> · vlan {String(link.vlan)}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function DeviceBody({
  device,
  onOpenDevice,
  onOpenCluster,
}: {
  device: DeviceDetail;
  onOpenDevice: (site: string, hostname: string) => void;
  onOpenCluster: (site: string, name: string) => void;
}) {
  const data = device.data;
  const networking = Array.isArray(data.networking) ? data.networking : [];
  const clusterRef = data.cluster_ref;
  const site = device.index.site;
  return (
    <div>
      <h1>{dash(data.hostname)}</h1>
      <dl className="facts">
        <div>
          <dt>Sitio</dt>
          <dd className="mono">{site}</dd>
        </div>
        <div>
          <dt>Rol</dt>
          <dd>{dash(data.role)}</dd>
        </div>
        <div>
          <dt>Clúster</dt>
          <dd>
            {clusterRef ? (
              <button
                type="button"
                className="text-link"
                onClick={() => onOpenCluster(device.index.cluster_ref_site || site, String(clusterRef))}
              >
                {String(clusterRef)}
              </button>
            ) : (
              "—"
            )}
          </dd>
        </div>
        <div>
          <dt>OS</dt>
          <dd>{dash(data.os)}</dd>
        </div>
        <div>
          <dt>Archivo</dt>
          <dd className="mono">{device.index.path}</dd>
        </div>
      </dl>
      <h3>Interfaces</h3>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Interfaz</th>
              <th>IP</th>
              <th>VLAN</th>
              <th>MAC</th>
              <th>connected_to</th>
            </tr>
          </thead>
          <tbody>
            {networking.map((iface, index) => {
              const peer = iface.connected_to?.device;
              const peerSite = iface.connected_to?.site || site;
              return (
                <tr key={`${iface.interface ?? iface.name ?? index}`}>
                  <td className="mono">{dash(iface.interface ?? iface.name)}</td>
                  <td className="mono">{dash(iface.ip)}</td>
                  <td>{dash(iface.vlan)}</td>
                  <td className="mono">{dash(iface.mac)}</td>
                  <td>
                    {peer ? (
                      <>
                        <button type="button" className="text-link" onClick={() => onOpenDevice(peerSite, peer)}>
                          {peerSite !== site ? `${peerSite}/` : ""}
                          {peer}
                        </button>
                        {iface.connected_to?.port ? <span className="muted"> {iface.connected_to.port}</span> : null}
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ComponentBody({
  cluster,
  componentId,
  charts,
  valuesDiff,
  onOpenDevice,
  onShowDiff,
  onShowRelease,
  onClear,
}: {
  cluster: ClusterDetail;
  componentId: string;
  charts: TemplateDetail["charts"];
  valuesDiff: ValuesDiff | null;
  onOpenDevice: (site: string, hostname: string) => void;
  onShowDiff?: () => void;
  onShowRelease?: (release: string, cluster?: string | null) => void;
  onClear?: () => void;
}) {
  const component = findDeployComponent(cluster, componentId, charts ?? []);
  if (!component) {
    return (
      <div>
        <h1>{componentId}</h1>
        <p className="muted">Ese componente no está en el YAML de despliegue ni en los charts del template.</p>
      </div>
    );
  }
  const release = component.release
    ? valuesDiff?.releases.find((item) => item.release === component.release) ?? null
    : null;
  const changed = (release?.entries ?? []).filter((entry) => entry.status !== "inherited");
  return (
    <div>
      <h1>{component.id}</h1>
      <p className="mono muted">{cluster.deployment?.path ?? cluster.template_path ?? cluster.path}</p>
      <p className="muted">Estado deseado declarado en YAML. Cambiar el archivo cambia lo que ISoT muestra.</p>
      {onClear ? (
        <p>
          <button type="button" className="text-link" onClick={onClear}>
            Volver al clúster {cluster.name}
          </button>
        </p>
      ) : null}
      <dl className="facts">
        <div>
          <dt>Herramienta</dt>
          <dd>{dash(component.tool)}</dd>
        </div>
        <div>
          <dt>Fase</dt>
          <dd>{dash(component.phase)}</dd>
        </div>
        <div>
          <dt>Dueño</dt>
          <dd>{dash(component.owner)}</dd>
        </div>
        <div>
          <dt>Versión</dt>
          <dd className="mono">{dash(component.version)}</dd>
        </div>
        <div>
          <dt>Release</dt>
          <dd className="mono">{dash(component.release)}</dd>
        </div>
        <div>
          <dt>Namespace</dt>
          <dd className="mono">{dash(component.namespace)}</dd>
        </div>
      </dl>
      {component.description ? <p>{component.description}</p> : null}
      {component.depends_on.length ? (
        <>
          <h3>Depende de</h3>
          <p className="mono">{component.depends_on.join(", ")}</p>
        </>
      ) : null}
      {component.hosts.length ? (
        <>
          <h3>Hosts</h3>
          <p>
            {component.hosts.map((hostname, index) => (
              <span key={hostname}>
                {index > 0 ? ", " : null}
                <button type="button" className="text-link" onClick={() => onOpenDevice(cluster.site, hostname)}>
                  {hostname}
                </button>
              </span>
            ))}
          </p>
        </>
      ) : null}
      {component.groups?.length ? (
        <>
          <h3>Grupos</h3>
          <p className="mono">{component.groups.join(", ")}</p>
        </>
      ) : null}
      {component.inputs?.length ? (
        <>
          <h3>Entradas</h3>
          <p className="mono">{component.inputs.join(", ")}</p>
        </>
      ) : null}
      {component.files?.length ? (
        <>
          <h3>YAML de configuración</h3>
          <ul className="member-list">
            {component.files.map((path) => (
              <li key={path} className="mono">
                {path}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {release ? (
        <>
          <h3>Values efectivos · {release.release}</h3>
          <p className="muted">
            chart {release.chart}
            {release.version ? ` · ${release.version}` : ""}
            {release.values_path ? ` · ${release.values_path}` : ""}
          </p>
          {changed.length ? (
            <ul className="member-list">
              {changed.map((entry) => (
                <li key={entry.path}>
                  <span className="mono">{entry.path}</span>
                  <span className="muted"> · {entry.status} · </span>
                  <span className="mono">{formatValue(entry.effective)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">sin overrides: el clúster hereda el template</p>
          )}
          <p>
            <button
              type="button"
              className="text-link"
              onClick={() => (onShowRelease ? onShowRelease(release.release, cluster.name) : onShowDiff?.())}
            >
              Ver diferencias de values vs template
            </button>
          </p>
        </>
      ) : component.release ? (
        <p className="muted">release {component.release}: values aún no cargados</p>
      ) : null}
      <p className="muted">Los YAML vinculados están debajo del grafo.</p>
    </div>
  );
}

function ClusterBody({
  cluster,
  ficha,
  focusVlan,
  onOpenDevice,
  onOpenTemplate,
  onOpenSite,
  onFocusVlan,
  onShowDiff,
  onShowRelease,
  onSelectComponent,
}: {
  cluster: ClusterDetail;
  ficha: SiteFicha | null;
  focusVlan: number | null;
  onOpenDevice: (site: string, hostname: string) => void;
  onOpenTemplate: (site: string, name: string) => void;
  onOpenSite: (id: string) => void;
  onFocusVlan?: (vlan: number | null) => void;
  onShowDiff?: () => void;
  onShowRelease?: (release: string, cluster?: string | null) => void;
  onSelectComponent?: (id: string | null) => void;
}) {
  const data = cluster.data;
  const templateRef = data.template_ref ? String(data.template_ref) : "";
  const nodes = Array.isArray(data.nodes) ? (data.nodes as Array<Record<string, unknown>>) : [];
  const nads = Array.isArray(data.nads) ? (data.nads as Array<Record<string, unknown>>) : [];
  const metallb = (data.metallb as Record<string, unknown> | undefined) || {};
  const pools = Array.isArray(metallb.pools) ? (metallb.pools as Array<Record<string, unknown>>) : [];
  const byRole = new Map<string, string[]>();
  for (const node of nodes) {
    const hostname = String(node.hostname ?? node.name ?? "");
    const roles = Array.isArray(node.roles) ? node.roles.map(String) : ["(sin rol)"];
    for (const role of roles) {
      const list = byRole.get(role) ?? [];
      list.push(hostname);
      byRole.set(role, list);
    }
  }
  return (
    <div>
      <h1>{cluster.name}</h1>
      <p className="mono muted">{cluster.path}</p>
      <dl className="facts">
        <div>
          <dt>Sitio</dt>
          <dd className="mono">{cluster.site}</dd>
        </div>
        <div>
          <dt>Kind</dt>
          <dd>{dash(data.kind)}</dd>
        </div>
        <div>
          <dt>Distro</dt>
          <dd>{dash(data.distro)}</dd>
        </div>
        <div>
          <dt>Versión</dt>
          <dd>{dash(data.version)}</dd>
        </div>
        <div>
          <dt>Template</dt>
          <dd>
            {templateRef ? (
              <button
                type="button"
                className="text-link"
                onClick={() => onOpenTemplate(cluster.template_site || "global", templateRef)}
              >
                {templateRef}
              </button>
            ) : (
              dash(data.template_note)
            )}
          </dd>
        </div>
        <div>
          <dt>pod CIDR</dt>
          <dd className="mono">{dash(data.pod_cidr)}</dd>
        </div>
        <div>
          <dt>svc CIDR</dt>
          <dd className="mono">{dash(data.service_cidr)}</dd>
        </div>
        <div>
          <dt>Estado</dt>
          <dd>{dash(cluster.status ?? data.status)}</dd>
        </div>
      </dl>
      {byRole.size > 0 ? (
        <>
          <h3>Nodos por rol</h3>
          {[...byRole.entries()].map(([role, hostnames]) => (
            <p key={role}>
              <span className="muted">{role}: </span>
              {hostnames.map((hostname, index) => (
                <span key={hostname}>
                  {index > 0 ? ", " : null}
                  <button type="button" className="text-link" onClick={() => onOpenDevice(cluster.site, hostname)}>
                    {hostname}
                  </button>
                </span>
              ))}
            </p>
          ))}
        </>
      ) : (
        <>
          <h3>Miembros (índice)</h3>
          <ul className="member-list">
            {cluster.members.map((hostname) => (
              <li key={hostname}>
                <button type="button" className="text-link" onClick={() => onOpenDevice(cluster.site, hostname)}>
                  {hostname}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      {templateRef ? (
        <p>
          <button type="button" className="text-link" onClick={onShowDiff}>
            Ver diferencias de values vs template
          </button>
        </p>
      ) : null}
      <h3>Overrides de values</h3>
      {Array.isArray(data.values_overrides) && (data.values_overrides as unknown[]).length > 0 ? (
        <ul className="member-list">
          {(data.values_overrides as Array<Record<string, unknown>>).map((item) => (
            <li key={String(item.release)}>
              {onShowRelease ? (
                <button type="button" className="text-link" onClick={() => onShowRelease(String(item.release), cluster.name)}>
                  {String(item.release)}
                </button>
              ) : (
                <span className="mono">{String(item.release)}</span>
              )}
              <span className="muted"> · values_inline</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">{templateRef ? "ningún override declarado" : "sin template"}</p>
      )}
      <h3>NADs</h3>
      {nads.length === 0 ? (
        <p className="muted">{dash(data.nads_note) === "—" ? "ninguno documentado" : dash(data.nads_note)}</p>
      ) : (
        <ul className="member-list">
          {nads.map((nad) => {
            const vlan = typeof nad.vlan === "number" ? nad.vlan : Number(nad.vlan);
            return (
              <li key={`${nad.namespace}/${nad.name}`}>
                <span className="mono">
                  {String(nad.namespace)}/{String(nad.name)}
                </span>{" "}
                {Number.isFinite(vlan) ? (
                  <button
                    type="button"
                    className="text-link"
                    onClick={() => {
                      onFocusVlan?.(vlan);
                      onOpenSite(cluster.site);
                    }}
                  >
                    vlan {vlan}
                  </button>
                ) : (
                  <span className="muted">vlan {dash(nad.vlan)}</span>
                )}
                <span className="muted"> · {dash(nad.subnet)}</span>
              </li>
            );
          })}
        </ul>
      )}
      <h3>MetalLB</h3>
      {pools.length === 0 ? (
        <p className="muted">sin pools</p>
      ) : (
        <ul className="member-list">
          {pools.map((pool) => (
            <li key={String(pool.name)}>
              <strong>{String(pool.name)}</strong>{" "}
              <span className="mono muted">{dash(pool.subnet)}</span>
              <div className="mono">{Array.isArray(pool.addresses) ? pool.addresses.join(", ") : "—"}</div>
            </li>
          ))}
        </ul>
      )}
      <VipTable
        vips={(cluster.vips ?? []).map((vip) => ({ ...vip, cluster: cluster.name }))}
        onOpenCluster={() => undefined}
        onFocusVlan={(vlan) => {
          onFocusVlan?.(vlan);
          if (vlan != null) onOpenSite(cluster.site);
        }}
      />
      {cluster.registries ? (
        <>
          <h3>Registries</h3>
          <p className="mono muted">{Object.keys((cluster.registries.mirrors as Record<string, unknown>) || cluster.registries).join(", ") || "declarados"}</p>
        </>
      ) : null}
      <h3>Insumos</h3>
      {(cluster.artifacts ?? []).length === 0 ? (
        <p className="muted">ningún certificado ni insumo con caducidad declarado</p>
      ) : (
        <ul className="member-list">
          {(cluster.artifacts ?? []).map((item) => (
            <li key={item.id}>
              <strong>{item.id}</strong>
              <span className="muted"> · {item.kind} · {artifactStateLabel(item.state)}</span>
              {item.expires_on ? <span className="mono muted"> · {item.expires_on}</span> : null}
              {item.days_left != null ? <span className="muted"> · {item.days_left} d</span> : null}
              {item.rotation ? <span className="muted"> · {item.rotation}</span> : null}
              {item.location ? <div className="mono muted">{item.location}</div> : null}
              {item.used_by?.length ? (
                <div>
                  {item.used_by.map((componentId, index) => (
                    <span key={componentId}>
                      {index > 0 ? ", " : null}
                      {onSelectComponent ? (
                        <button type="button" className="text-link" onClick={() => onSelectComponent(componentId)}>
                          {componentId}
                        </button>
                      ) : (
                        <span className="mono">{componentId}</span>
                      )}
                    </span>
                  ))}
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {(cluster.config_files ?? []).length > 0 ? (
        <>
          <h3>YAML de configuración</h3>
          <ul className="member-list">
            {(cluster.config_files ?? []).map((item) => (
              <li key={`${item.role}-${item.component ?? ""}-${item.path}`}>
                <span className="mono">{item.path}</span>
                <span className="muted"> · {item.role}</span>
                {item.component ? <span className="muted"> · {item.component}</span> : null}
                {!item.exists ? <span className="muted"> · falta</span> : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <DeploymentBlocks
        deployments={cluster.deployment ? [cluster.deployment] : []}
        procedures={cluster.procedures ?? []}
        onOpenCluster={() => undefined}
        onShowRelease={(release) => onShowRelease?.(release, cluster.name)}
        onOpenDevice={(hostname) => onOpenDevice(cluster.site, hostname)}
        onSelectComponent={onSelectComponent}
      />
      {(cluster.observed ?? []).length > 0 ? (
        <>
          <h3>Observado</h3>
          <ul className="member-list">
            {(cluster.observed ?? []).map((item) => (
              <li key={String(item.id || item.path || item.release)}>
                <span className="mono">{item.release || item.id || "captura"}</span>
                {item.error ? <span className="muted"> · {item.error}</span> : null}
                {(item.differences ?? []).length === 0 && !item.error ? <span className="muted"> · coincide</span> : null}
                {(item.differences ?? []).map((diff) => (
                  <div key={diff.path} className="mono muted">
                    {diff.path}: {formatValue(diff.declared)} → {formatValue(diff.observed)}
                  </div>
                ))}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {focusVlan != null ? (
        <p className="muted">VLAN {focusVlan}: {hostsOnVlan(ficha, focusVlan).length} host(s) con IP</p>
      ) : null}
    </div>
  );
}

function VipTable({
  vips,
  onOpenCluster,
  onFocusVlan,
}: {
  vips: SiteVip[];
  onOpenCluster: (name: string) => void;
  onFocusVlan?: (vlan: number | null) => void;
}) {
  if (vips.length === 0) return null;
  return (
    <>
      <h3>VIPs</h3>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Nombre</th>
              <th>IP</th>
              <th>Dónde</th>
            </tr>
          </thead>
          <tbody>
            {vips.map((vip) => (
              <tr key={`${vip.cluster}-${vip.name}-${vip.ip}`}>
                <td>
                  <button type="button" className="text-link" onClick={() => onOpenCluster(vip.cluster)}>
                    {vip.cluster}/{vip.name}
                  </button>
                </td>
                <td className="mono">{vip.ip}</td>
                <td>
                  {vip.vlan != null ? (
                    <button type="button" className="text-link" onClick={() => onFocusVlan?.(vip.vlan)}>
                      {vipSubnetLabel(vip)}
                    </button>
                  ) : (
                    <span className="muted">{vipSubnetLabel(vip)}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function SubnetTable({
  subnets,
  focusVlan,
  onFocusVlan,
}: {
  subnets: SiteFicha["subnets"];
  focusVlan: number | null;
  onFocusVlan?: (vlan: number | null) => void;
}) {
  if (subnets.length === 0) return null;
  return (
    <>
      <h3>Subredes</h3>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Nombre</th>
              <th>CIDR</th>
              <th>VLAN</th>
            </tr>
          </thead>
          <tbody>
            {subnets.map((subnet) => (
              <tr key={subnet.name} className={focusVlan != null && subnet.vlan === focusVlan ? "is-focus" : undefined}>
                <td>{subnet.name}</td>
                <td className="mono">{subnet.cidr || "—"}</td>
                <td>
                  {subnet.vlan != null ? (
                    <button type="button" className="text-link" onClick={() => onFocusVlan?.(subnet.vlan === focusVlan ? null : subnet.vlan)}>
                      {subnet.vlan}
                    </button>
                  ) : (
                    "—"
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function DeploymentBlocks({
  deployments,
  procedures,
  onOpenCluster,
  onShowRelease,
  onOpenDevice,
  onSelectComponent,
}: {
  deployments: DeploymentFicha[];
  procedures: ProcedureFicha[];
  onOpenCluster: (name: string) => void;
  onShowRelease?: (release: string, cluster?: string | null) => void;
  onOpenDevice?: (hostname: string) => void;
  onSelectComponent?: (id: string | null) => void;
}) {
  if (deployments.length === 0 && procedures.length === 0) return null;
  return (
    <>
      {deployments.map((deployment) => (
        <div key={deployment.id}>
          <h3>Despliegue {deployment.id}</h3>
          {deployment.cluster ? (
            <p>
              <button type="button" className="text-link" onClick={() => onOpenCluster(deployment.cluster as string)}>
                {deployment.cluster}
              </button>
              {deployment.status ? <span className="muted"> · {deployment.status}</span> : null}
            </p>
          ) : null}
          {componentsByPhase(deployment).map((group) => (
            <div key={`${deployment.id}-${group.phase}`}>
              <p className="muted">{group.phase}</p>
              <ul className="member-list">
                {group.rows.map((row) => (
                  <li key={row.id}>
                    {onSelectComponent ? (
                      <button type="button" className="text-link mono" onClick={() => onSelectComponent(row.id)}>
                        {row.id}
                      </button>
                    ) : (
                      <span className="mono">{row.id}</span>
                    )}
                    <span className="muted">
                      {" "}
                      · {row.tool}
                      {row.version ? ` · ${row.version}` : ""}
                    </span>
                    {row.release && onShowRelease ? (
                      <>
                        {" "}
                        <button type="button" className="text-link" onClick={() => onShowRelease(row.release as string, deployment.cluster)}>
                          {row.release}
                        </button>
                      </>
                    ) : null}
                    {row.hosts?.length && onOpenDevice
                      ? row.hosts.map((hostname) => (
                          <span key={hostname}>
                            {" "}
                            <button type="button" className="text-link" onClick={() => onOpenDevice(hostname)}>
                              {hostname}
                            </button>
                          </span>
                        ))
                      : null}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      ))}
      {procedures.length > 0 ? (
        <>
          <h3>Procedimientos</h3>
          <ul className="member-list">
            {procedures.map((item) => (
              <li key={item.id}>
                <span className="mono">{item.id}</span>
                <span className="muted">
                  {item.phase ? ` · ${item.phase}` : ""}
                  {item.cluster ? ` · ${item.cluster}` : ""}
                </span>
                {item.steps.map((step) => (
                  <div key={step.id} className="muted">
                    {step.title}
                  </div>
                ))}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </>
  );
}

function EvidenceList({ runs }: { runs: SiteFicha["evidence"] }) {
  if (runs.length === 0) return null;
  return (
    <>
      <h3>Evidencias</h3>
      <ul className="member-list">
        {runs.map((run) => (
          <li key={run.id}>
            <span className="mono">{run.date}</span>
            <span className="muted">
              {" "}
              · {run.tool} · {run.result}
            </span>
            <div className="mono muted">{run.report}</div>
          </li>
        ))}
      </ul>
    </>
  );
}

function TemplateBody({
  template,
  onOpenCluster,
  onShowExplorer,
}: {
  template: TemplateDetail;
  onOpenCluster: (site: string, name: string) => void;
  onShowExplorer?: () => void;
}) {
  const data = template.data;
  const cni = data.cni as Record<string, unknown> | undefined;
  return (
    <div>
      <h1>{template.name}</h1>
      <p className="mono muted">{template.path}</p>
      <dl className="facts">
        <div>
          <dt>Ámbito</dt>
          <dd>{template.site === "global" ? "global" : template.site}</dd>
        </div>
        <div>
          <dt>Versión</dt>
          <dd>{dash(data.version)}</dd>
        </div>
        <div>
          <dt>Distro</dt>
          <dd>{dash(data.distro)}</dd>
        </div>
        <div>
          <dt>K8s</dt>
          <dd className="mono">{dash(data.kubernetes_version)}</dd>
        </div>
        <div>
          <dt>CNI</dt>
          <dd>{dash(cni?.primary)}</dd>
        </div>
        <div>
          <dt>Nota</dt>
          <dd>{dash(data.note ?? data.description)}</dd>
        </div>
      </dl>
      <p>
        <button type="button" className="text-link" onClick={onShowExplorer}>
          Abrir explorador de charts y values
        </button>
      </p>
      <h3>Charts</h3>
      {(template.charts ?? []).length === 0 ? (
        <p className="muted">{dash(data.charts_note) === "—" ? "ningún Helm release documentado" : dash(data.charts_note)}</p>
      ) : (
        <ul className="member-list">
          {template.charts.map((chart) => (
            <li key={chart.name}>
              <span className="mono">{chart.name}</span>{" "}
              <span className="muted">
                {chart.version || "versión faltante"} · {chart.values_source}
              </span>
            </li>
          ))}
        </ul>
      )}
      <h3>Clústeres que lo usan</h3>
      {template.used_by.length === 0 ? (
        <p className="muted">Ningún clúster referencia este template.</p>
      ) : (
        <ul className="member-list">
          {template.used_by.map((item) => {
            const parsed = splitUsedBy(item);
            return (
              <li key={item}>
                <button
                  type="button"
                  className="text-link"
                  onClick={() => onOpenCluster(parsed.site || template.site, parsed.name)}
                >
                  {item}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function DiffEntityBody({
  entity,
  onSelectChild,
  onShowFile,
}: {
  entity: DiffEntity;
  onSelectChild?: (id: string) => void;
  onShowFile?: (path: string) => void;
}) {
  const counts = entity.child_counts;
  const children = entity.children ?? [];
  return (
    <div>
      <h1>{entity.label}</h1>
      <p className="mono muted">
        {entity.kind} · {entity.site || "global"} · {entity.id}
      </p>
      {entity.path && onShowFile ? (
        <p>
          <button type="button" className="text-link" id="diff-entity-file" onClick={() => onShowFile(entity.path as string)}>
            Ver diff del YAML ({entity.path})
          </button>
        </p>
      ) : null}
      <dl className="facts">
        <div>
          <dt>Estado</dt>
          <dd>
            {entity.status}
            {entity.inherited ? " (por hijos)" : ""}
          </dd>
        </div>
        <div>
          <dt>Rutas</dt>
          <dd>{entity.changes.length}</dd>
        </div>
        {counts && (counts.added || counts.removed || counts.modified) ? (
          <div>
            <dt>Hijos</dt>
            <dd>
              +{counts.added} −{counts.removed} ~{counts.modified}
            </dd>
          </div>
        ) : null}
      </dl>
      {children.length > 0 ? (
        <>
          <h3>Entidades hijas cambiadas</h3>
          <ul className="member-list">
            {children.map((child) => (
              <li key={child.id}>
                <span className={`diff-mark ${child.status}`}>
                  {child.status === "added" ? "+" : child.status === "removed" ? "−" : "~"}
                </span>{" "}
                {onSelectChild ? (
                  <button type="button" className="text-link" onClick={() => onSelectChild(child.id)}>
                    {child.label}
                  </button>
                ) : (
                  <span>{child.label}</span>
                )}
                <span className="muted">
                  {" "}
                  · {child.kind}
                  {child.site ? ` · ${child.site}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {entity.changes.length === 0 ? (
        <p className="muted">
          {entity.inherited ? "Sin diferencias propias; el cambio está en los hijos." : "Sin diferencias en el payload."}
        </p>
      ) : (
        <div className="table-wrap">
          <table className="diff-table">
            <thead>
              <tr>
                <th>Ruta</th>
                <th>Antes</th>
                <th>Después</th>
              </tr>
            </thead>
            <tbody>
              {entity.changes.map((row) => (
                <tr key={row.path} className={`diff-row ${row.status === "modified" ? "overridden" : row.status}`}>
                  <td className="mono">{row.path}</td>
                  <td className="mono">{row.status === "added" ? "—" : formatValue(row.before)}</td>
                  <td className="mono">{row.status === "removed" ? "—" : formatValue(row.after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
