import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { compactRecord, componentDetailYaml, toYaml } from "./yamlDump.ts";

describe("toYaml", () => {
  it("serializa el componente de despliegue", () => {
    const yaml = toYaml(
      compactRecord({
        id: "baseline",
        tool: "ansible",
        phase: "bootstrap",
        owner: "ansible",
        version: null,
        hosts: ["edge2-worker-01", "edge2-worker-02"],
        groups: ["edge2_bm"],
        inputs: ["versions", "scope"],
      }),
    );
    assert.equal(
      yaml,
      [
        "id: baseline",
        "tool: ansible",
        "phase: bootstrap",
        "owner: ansible",
        "hosts:",
        "  - edge2-worker-01",
        "  - edge2-worker-02",
        "groups:",
        "  - edge2_bm",
        "inputs:",
        "  - versions",
        "  - scope",
        "",
      ].join("\n"),
    );
  });

  it("incluye las entradas declaradas del componente", () => {
    const yaml = componentDetailYaml(
      { id: "baseline", tool: "ansible", inputs: ["versions"] },
      [
        { id: "versions", kind: "file-txt", path: "deployments/inputs/chart-versions.txt" },
        { id: "scope", kind: "file-conf", path: "deployments/inputs/scope.conf" },
      ],
    );
    assert.match(yaml, /^component:\n/);
    assert.match(yaml, /path: deployments\/inputs\/chart-versions.txt/);
    assert.doesNotMatch(yaml, /scope\.conf/);
  });
});
