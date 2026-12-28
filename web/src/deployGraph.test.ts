import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { clusterDeployGraph, componentNodeId, findDeployComponent } from "./deployGraph.ts";
import type { ClusterDetail } from "./types.ts";

const cluster: ClusterDetail = {
  name: "edge2-edge",
  site: "edge2",
  path: "sites/edge2/clusters/edge2-edge.yaml",
  members: ["edge2-worker-01"],
  data: { template_ref: "edge-hosted" },
  deployment: {
    id: "edge2-edge",
    path: "deployments/edge2-edge.yaml",
    site: "edge2",
    cluster: "edge2-edge",
    status: "draft",
    description: null,
    phase_order: ["bootstrap", "day-1"],
    ordered: [
      {
        id: "baseline",
        tool: "ansible",
        phase: "bootstrap",
        owner: "ansible",
        version: null,
        release: null,
        depends_on: [],
        hosts: ["edge2-worker-01"],
      },
      {
        id: "edge-chart",
        tool: "helm",
        phase: "day-1",
        owner: "helm",
        version: "0.9.1",
        release: "edge",
        depends_on: ["baseline"],
        hosts: [],
      },
    ],
  },
};

describe("clusterDeployGraph", () => {
  it("arma nodos por fase y aristas depends_on", () => {
    const graph = clusterDeployGraph(cluster);
    assert.equal(graph.view, "deployment");
    assert.deepEqual(
      graph.nodes.map((node) => node.hostname),
      ["baseline", "edge-chart"],
    );
    assert.equal(graph.nodes[1]?.role, "day-1");
    assert.equal(graph.edges.length, 1);
    assert.equal(graph.edges[0]?.source, componentNodeId("edge2", "edge2-edge", "baseline"));
    assert.equal(graph.edges[0]?.target, componentNodeId("edge2", "edge2-edge", "edge-chart"));
  });

  it("sin deployments usa los charts del template", () => {
    const bare: ClusterDetail = { ...cluster, deployment: null };
    const graph = clusterDeployGraph(bare, [
      {
        name: "edge",
        repo: null,
        chart: "edge",
        version: "0.9.1",
        namespace: "edge",
        order: 1,
        depends_on: [],
        values_ref: "values/edge.yaml",
        values_source: "ref",
        has_values: true,
        note: null,
      },
    ]);
    assert.equal(graph.nodes.length, 1);
    assert.equal(graph.nodes[0]?.hostname, "edge");
    assert.equal(graph.nodes[0]?.kind, "helm");
  });

  it("encuentra el componente o el chart", () => {
    assert.equal(findDeployComponent(cluster, "edge-chart")?.release, "edge");
    assert.equal(findDeployComponent({ ...cluster, deployment: null }, "edge", [
      {
        name: "edge",
        repo: null,
        chart: "edge",
        version: "0.9.1",
        namespace: "edge",
        order: 1,
        depends_on: [],
        values_ref: null,
        values_source: "missing",
        has_values: false,
        note: null,
      },
    ])?.tool, "helm");
  });
});
