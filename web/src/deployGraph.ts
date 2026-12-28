/** Grafo del estado deseado de un clúster: componentes de deployments/ o charts del template. */

import type { ChartMeta, ClusterDetail, DeploymentComponent, GraphEdge, GraphNode, GraphPayload } from "./types";

export function componentNodeId(site: string, cluster: string, id: string): string {
  return `component:${site}:${cluster}:${id}`;
}

function componentNode(
  cluster: ClusterDetail,
  item: Pick<DeploymentComponent, "id" | "tool" | "phase" | "version" | "release"> & { path?: string | null },
): GraphNode {
  return {
    id: componentNodeId(cluster.site, cluster.name, item.id),
    hostname: item.id,
    site: cluster.site,
    role: item.phase || "sin-fase",
    ip: item.version || item.release || null,
    kind: item.tool || "component",
    cluster_ref: cluster.name,
    path: item.path ?? cluster.deployment?.path ?? cluster.path,
    entity: "component",
    description: item.release,
  };
}

function edge(source: string, target: string): GraphEdge {
  return {
    id: `${source}->${target}`,
    source,
    target,
    vlans: [],
    ports: [],
  };
}

/** Componentes declarados, o charts del template si el clúster no tiene deployments/. */
export function clusterDeployGraph(cluster: ClusterDetail, charts: ChartMeta[] = []): GraphPayload {
  const ordered = cluster.deployment?.ordered ?? [];
  if (ordered.length) {
    const nodes = ordered.map((item) => componentNode(cluster, item));
    const known = new Set(ordered.map((item) => item.id));
    const edges: GraphEdge[] = [];
    for (const item of ordered) {
      for (const dep of item.depends_on ?? []) {
        if (!known.has(dep)) continue;
        edges.push(edge(componentNodeId(cluster.site, cluster.name, dep), componentNodeId(cluster.site, cluster.name, item.id)));
      }
    }
    return { nodes, edges, view: "deployment" };
  }
  if (charts.length) {
    const nodes = charts.map((chart) =>
      componentNode(cluster, {
        id: chart.name,
        tool: "helm",
        phase: "charts",
        version: chart.version,
        release: chart.name,
        path: cluster.template_path,
      }),
    );
    const known = new Set(charts.map((chart) => chart.name));
    const edges: GraphEdge[] = [];
    for (const chart of charts) {
      for (const dep of chart.depends_on ?? []) {
        if (!known.has(dep)) continue;
        edges.push(edge(componentNodeId(cluster.site, cluster.name, dep), componentNodeId(cluster.site, cluster.name, chart.name)));
      }
    }
    return { nodes, edges, view: "deployment" };
  }
  return { nodes: [], edges: [], view: "deployment" };
}

export function findDeployComponent(
  cluster: ClusterDetail | null,
  componentId: string | null,
  charts: ChartMeta[] = [],
): DeploymentComponent | null {
  if (!cluster || !componentId) return null;
  const fromDeploy = cluster.deployment?.ordered.find((item) => item.id === componentId);
  if (fromDeploy) return fromDeploy;
  const chart = charts.find((item) => item.name === componentId);
  if (!chart) return null;
  return {
    id: chart.name,
    tool: "helm",
    phase: "charts",
    owner: "helm",
    version: chart.version,
    release: chart.name,
    depends_on: chart.depends_on ?? [],
    hosts: [],
  };
}
