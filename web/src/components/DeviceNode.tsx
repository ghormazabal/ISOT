import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import type { GraphNode } from "../types";

type DeviceFlowNode = Node<GraphNode, "device">;

function diffClass(status: GraphNode["diff_status"]): string {
  return status ? ` diff-${status}` : "";
}

function FindingBadge({
  severity,
  counts,
}: {
  severity: GraphNode["finding_severity"];
  counts: GraphNode["finding_counts"];
}) {
  if (!severity) return null;
  const n = (counts?.error || 0) + (counts?.warning || 0) + (counts?.info || 0);
  return (
    <span className={`finding-badge sev-${severity}`}>
      {severity}
      {n > 1 ? ` · ${n}` : ""}
    </span>
  );
}

function DiffBadge({ counts }: { counts: GraphNode["diff_counts"] }) {
  if (!counts) return null;
  const added = counts.added || 0;
  const removed = counts.removed || 0;
  const modified = counts.modified || 0;
  if (!added && !removed && !modified) return null;
  return (
    <span className="diff-badge">
      {added ? <span className="add">+{added}</span> : null}
      {removed ? <span className="del">−{removed}</span> : null}
      {modified ? <span className="mod">~{modified}</span> : null}
    </span>
  );
}

export function DeviceNode({ data, selected }: NodeProps<DeviceFlowNode>) {
  return (
    <div className={`device-node kind-${data.kind ?? "otros"}${selected ? " is-selected" : ""}${diffClass(data.diff_status)}${data.finding_severity ? ` sev-${data.finding_severity}` : ""}`}>
      <Handle type="target" position={Position.Left} />
      <strong>{data.hostname}</strong>
      <span className="muted">{data.role ?? "sin rol"}</span>
      <span className="mono">{data.ip ?? "sin-ip"}</span>
      {data.diff_status === "added" ? <span className="nuevo-badge">nuevo</span> : <DiffBadge counts={data.diff_counts} />}
      <FindingBadge severity={data.finding_severity} counts={data.finding_counts} />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

type ClusterFlowNode = Node<GraphNode, "clusterNode">;
type TemplateFlowNode = Node<GraphNode, "templateNode">;
type NetworkFlowNode = Node<GraphNode, "networkNode">;
type ReleaseFlowNode = Node<GraphNode, "releaseNode">;

export function ClusterGraphNode({ data, selected }: NodeProps<ClusterFlowNode>) {
  return (
    <div className={`device-node kind-cluster${selected ? " is-selected" : ""}${diffClass(data.diff_status)}${data.finding_severity ? ` sev-${data.finding_severity}` : ""}`}>
      <Handle type="target" position={Position.Left} />
      <strong>{data.hostname}</strong>
      <span className="muted">clúster · {data.role ?? "—"}</span>
      <span className="mono">{data.ip ?? ""}</span>
      {data.diff_status === "added" ? <span className="nuevo-badge">nuevo</span> : <DiffBadge counts={data.diff_counts} />}
      <FindingBadge severity={data.finding_severity} counts={data.finding_counts} />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

export function TemplateGraphNode({ data, selected }: NodeProps<TemplateFlowNode>) {
  return (
    <div className={`device-node kind-template${selected ? " is-selected" : ""}${diffClass(data.diff_status)}`}>
      <Handle type="target" position={Position.Left} />
      <strong>{data.hostname}</strong>
      <span className="muted">template{data.site ? ` · ${data.site}` : ""}</span>
      <span className="mono">{data.ip ?? ""}</span>
      <DiffBadge counts={data.diff_counts} />
      <FindingBadge severity={data.finding_severity} counts={data.finding_counts} />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

export function NetworkGraphNode({ data, selected }: NodeProps<NetworkFlowNode>) {
  return (
    <div className={`device-node kind-network${selected ? " is-selected" : ""}${diffClass(data.diff_status)}`}>
      <Handle type="target" position={Position.Left} />
      <strong>{data.hostname}</strong>
      <span className="muted">VLAN / red</span>
      <span className="mono">{data.site ?? ""}</span>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

type ComponentFlowNode = Node<GraphNode, "componentNode">;

export function ComponentGraphNode({ data, selected }: NodeProps<ComponentFlowNode>) {
  return (
    <div className={`device-node kind-component kind-${data.kind ?? "component"}${selected ? " is-selected" : ""}${diffClass(data.diff_status)}`}>
      <Handle type="target" position={Position.Left} />
      <strong>{data.hostname}</strong>
      <span className="muted">
        {data.kind ?? "componente"}
        {data.role ? ` · ${data.role}` : ""}
      </span>
      <span className="mono">{data.ip ?? data.description ?? ""}</span>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

export function ReleaseGraphNode({ data, selected }: NodeProps<ReleaseFlowNode>) {
  return (
    <div className={`device-node kind-release${selected ? " is-selected" : ""}${diffClass(data.diff_status)}`}>
      <Handle type="target" position={Position.Left} />
      <strong>{data.hostname}</strong>
      <span className="muted">Helm release</span>
      <span className="mono">{data.site ?? "global"}</span>
      <DiffBadge counts={data.diff_counts} />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

type SiteFlowNode = Node<GraphNode, "siteNode">;

function SiteFindingCounters({ counts }: { counts: GraphNode["finding_counts"] }) {
  if (!counts) return null;
  const total = (counts.error || 0) + (counts.warning || 0) + (counts.info || 0);
  if (!total) return null;
  return (
    <span className="site-findings" title="Hallazgos del sitio (clic para abrirlo)">
      {counts.error ? <span className="sev-pill sev-error">{counts.error}</span> : null}
      {counts.warning ? <span className="sev-pill sev-warning">{counts.warning}</span> : null}
      {counts.info ? <span className="sev-pill sev-info">{counts.info}</span> : null}
    </span>
  );
}

export function SiteGraphNode({ data, selected }: NodeProps<SiteFlowNode>) {
  return (
    <div className={`device-node kind-site${selected ? " is-selected" : ""}${diffClass(data.diff_status)}`}>
      <Handle type="target" position={Position.Left} />
      <strong className="site-title">
        {data.hostname}
        <SiteFindingCounters counts={data.finding_counts} />
      </strong>
      <span className="muted">sitio</span>
      <span className="mono">{data.ip ?? ""}</span>
      {data.diff_status === "added" ? <span className="nuevo-badge">nuevo</span> : <DiffBadge counts={data.diff_counts} />}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
