import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildFlow, reuseMeasured } from "./layout.ts";
import type { GraphPayload } from "./types.ts";

describe("reuseMeasured", () => {
  it("copia measured del nodo previo con el mismo id", () => {
    const previous = [{ id: "a", measured: { width: 236, height: 54 }, width: 236, height: 54 }];
    const next = [{ id: "a", data: { hostname: "n1" } }];
    const merged = reuseMeasured(next, previous);
    assert.deepEqual(merged[0]?.measured, { width: 236, height: 54 });
    assert.equal(merged[0]?.width, 236);
    assert.equal(merged[0]?.height, 54);
  });

  it("deja el nodo nuevo sin measured", () => {
    const merged = reuseMeasured([{ id: "b" }], [{ id: "a", measured: { width: 10, height: 10 } }]);
    assert.equal(merged[0]?.measured, undefined);
  });
});

describe("buildFlow deployment", () => {
  it("agrupa componentes por fase", () => {
    const graph: GraphPayload = {
      view: "deployment",
      nodes: [
        {
          id: "component:edge2:edge2-edge:baseline",
          hostname: "baseline",
          role: "bootstrap",
          ip: null,
          kind: "ansible",
          cluster_ref: "edge2-edge",
          path: "deployments/edge2-edge.yaml",
          entity: "component",
        },
        {
          id: "component:edge2:edge2-edge:edge-chart",
          hostname: "edge-chart",
          role: "day-1",
          ip: "0.9.1",
          kind: "helm",
          cluster_ref: "edge2-edge",
          path: "deployments/edge2-edge.yaml",
          entity: "component",
        },
      ],
      edges: [],
    };
    const flow = buildFlow(graph, "kind");
    const groups = flow.nodes.filter((node) => node.type === "clusterGroup").map((node) => node.id);
    assert.deepEqual(groups, ["group:bootstrap", "group:day-1"]);
    assert.equal(flow.nodes.find((node) => node.id.endsWith("edge-chart"))?.type, "componentNode");
    const bootstrap = flow.nodes.find((node) => node.id === "group:bootstrap");
    const day1 = flow.nodes.find((node) => node.id === "group:day-1");
    assert.equal(bootstrap?.position.y, day1?.position.y);
    assert.ok((day1?.position.x ?? 0) > (bootstrap?.position.x ?? 0));
  });

  it("con cuatro fases arma una grilla de dos columnas", () => {
    const phases = ["bootstrap", "day-1", "day-2", "cutover"];
    const graph: GraphPayload = {
      view: "deployment",
      nodes: phases.map((phase, index) => ({
        id: `component:edge2:edge2-edge:c${index}`,
        hostname: `c${index}`,
        role: phase,
        ip: null,
        kind: "kubectl",
        cluster_ref: "edge2-edge",
        path: "deployments/edge2-edge.yaml",
        entity: "component" as const,
      })),
      edges: [],
    };
    const flow = buildFlow(graph, "kind");
    const day2 = flow.nodes.find((node) => node.id === "group:day-2");
    const bootstrap = flow.nodes.find((node) => node.id === "group:bootstrap");
    assert.equal(day2?.position.x, bootstrap?.position.x);
    assert.ok((day2?.position.y ?? 0) > (bootstrap?.position.y ?? 0));
  });
});
