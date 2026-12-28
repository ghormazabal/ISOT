/** Ficha de sitio/clúster: correlaciones VIP → pool → VLAN → hosts. */

import type { DeploymentFicha, SiteFicha, SiteVip, VlanHost } from "./types";

export function dashList(values: string[] | undefined | null): string {
  const items = (values ?? []).map((item) => String(item).trim()).filter(Boolean);
  return items.length ? items.join(", ") : "—";
}

export function vipSubnetLabel(vip: Pick<SiteVip, "subnet" | "vlan" | "pool">): string {
  const parts = [vip.pool, vip.subnet, vip.vlan != null ? `vlan ${vip.vlan}` : null].filter(Boolean);
  return parts.length ? parts.join(" · ") : "—";
}

export function hostsOnVlan(ficha: SiteFicha | null, vlan: number | null | undefined): VlanHost[] {
  if (!ficha || vlan == null) return [];
  return ficha.hosts_by_vlan[String(vlan)] ?? [];
}

export function deploymentForCluster(ficha: SiteFicha | null, cluster: string): DeploymentFicha | null {
  if (!ficha) return null;
  return ficha.deployments.find((item) => item.cluster === cluster) ?? ficha.deployments.find((item) => !item.cluster) ?? null;
}

export function componentsByPhase(deployment: DeploymentFicha | null): Array<{ phase: string; rows: DeploymentFicha["ordered"] }> {
  if (!deployment) return [];
  const phases = deployment.phase_order.length ? deployment.phase_order : [...new Set(deployment.ordered.map((row) => row.phase))];
  return phases
    .map((phase) => ({ phase, rows: deployment.ordered.filter((row) => row.phase === phase) }))
    .filter((group) => group.rows.length > 0);
}

export function artifactStateLabel(state: string | null | undefined): string {
  if (state === "expired") return "caducado";
  if (state === "renew") return "renovar";
  if (state === "ok") return "vigente";
  return "sin fecha";
}

const CLUSTER_FILE_ROLES = new Set(["cluster", "deployment", "template", "input"]);

export function configFilesFor(
  files: Array<{ path: string; role?: string; component?: string | null }> | undefined,
  componentId: string | null,
): Array<{ path: string; role?: string; component?: string | null }> {
  const rows = files ?? [];
  const scoped = !componentId
    ? rows
    : rows.filter((item) => {
        if (item.component) return item.component === componentId;
        if (item.role === "values") return false;
        return !item.role || CLUSTER_FILE_ROLES.has(item.role);
      });
  const seen = new Set<string>();
  return scoped.filter((item) => {
    if (seen.has(item.path)) return false;
    seen.add(item.path);
    return true;
  });
}

export function serviceEntries(services: SiteFicha["services"] | undefined): Array<{ key: string; value: string }> {
  if (!services) return [];
  const keys = ["ntp", "dns", "syslog", "http_proxy"] as const;
  return keys
    .map((key) => ({ key, value: dashList(services[key]) }))
    .filter((item) => item.value !== "—");
}
