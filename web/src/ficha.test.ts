import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { artifactStateLabel, componentsByPhase, configFilesFor, dashList, hostsOnVlan, serviceEntries, vipSubnetLabel } from "./ficha.ts";
import type { SiteFicha } from "./types.ts";

const ficha = {
  site: "core1",
  services: { ntp: ["10.16.1.11"], dns: ["10.16.1.13"], syslog: [] },
  subnets: [],
  gaps: [],
  fabric: null,
  hardening: null,
  clusters: [],
  vips: [],
  hosts_by_vlan: { "400": [{ hostname: "core1-cp-01", ip: "10.16.4.21", interface: "SERVICES" }] },
  deployments: [
    {
      id: "core1-platform",
      path: "deployments/core1-platform.yaml",
      site: "core1",
      cluster: "core1-platform",
      status: "active",
      description: null,
      phase_order: ["bootstrap", "day-1"],
      ordered: [
        { id: "baseline", tool: "ansible", phase: "bootstrap", owner: "ansible", version: null, release: null, depends_on: [], hosts: [] },
        { id: "metallb", tool: "helm", phase: "day-1", owner: "fleet", version: "0.14.9", release: "metallb", depends_on: ["baseline"], hosts: [] },
      ],
    },
  ],
  procedures: [],
  evidence: [],
} as SiteFicha;

describe("ficha", () => {
  it("lista servicios canónicos y omite vacíos", () => {
    assert.equal(dashList(["10.0.0.1", ""]), "10.0.0.1");
    assert.deepEqual(
      serviceEntries(ficha.services).map((item) => item.key),
      ["ntp", "dns"],
    );
  });

  it("etiqueta VIP con pool, subred y VLAN", () => {
    assert.equal(vipSubnetLabel({ pool: "services", subnet: "SERVICES", vlan: 400 }), "services · SERVICES · vlan 400");
    assert.equal(vipSubnetLabel({ pool: null, subnet: null, vlan: null }), "—");
  });

  it("hosts de una VLAN y orden por fase", () => {
    assert.equal(hostsOnVlan(ficha, 400)[0]?.hostname, "core1-cp-01");
    assert.deepEqual(hostsOnVlan(ficha, 10), []);
    const groups = componentsByPhase(ficha.deployments[0] ?? null);
    assert.deepEqual(
      groups.map((item) => item.phase),
      ["bootstrap", "day-1"],
    );
    assert.equal(groups[1]?.rows[0]?.release, "metallb");
  });

  it("etiqueta insumos y acota YAML al componente", () => {
    assert.equal(artifactStateLabel("renew"), "renovar");
    assert.equal(artifactStateLabel("expired"), "caducado");
    const files = [
      { path: "deployments/core1-platform.yaml", role: "deployment", component: null },
      { path: "values/platform.yaml", role: "values", component: "platform-chart" },
      { path: "values/metallb.yaml", role: "values", component: "metallb" },
      { path: "layers/hardening/vars.yaml", role: "layer", component: null },
      { path: "values/metallb.yaml", role: "component", component: "metallb" },
    ];
    assert.deepEqual(
      configFilesFor(files, "metallb").map((item) => item.path),
      ["deployments/core1-platform.yaml", "values/metallb.yaml"],
    );
  });
});
