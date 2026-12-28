import { useEffect, useState } from "react";

import { api } from "../api";
import { findDeployComponent } from "../deployGraph";
import type { ChartMeta, ChartValues, ClusterDetail } from "../types";
import { componentDetailYaml, toYaml } from "../yamlDump";

type YamlBlock = {
  id: string;
  path: string;
  body: string;
};

type Props = {
  cluster: ClusterDetail;
  componentId: string | null;
  charts?: ChartMeta[];
};

export function ComponentYamlPane({ cluster, componentId, charts = [] }: Props) {
  const component = findDeployComponent(cluster, componentId, charts);
  const [values, setValues] = useState<ChartValues | null>(null);
  const [valuesError, setValuesError] = useState<string | null>(null);

  useEffect(() => {
    setValues(null);
    setValuesError(null);
    if (!component?.release) return;
    const templateRef = cluster.data.template_ref ? String(cluster.data.template_ref) : "";
    if (!templateRef) return;
    let cancelled = false;
    api
      .templateValues(cluster.template_site || "global", templateRef, component.release)
      .then((payload) => {
        if (!cancelled) setValues(payload);
      })
      .catch((err: Error) => {
        if (!cancelled) setValuesError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [cluster, component?.release]);

  if (!componentId) {
    return (
      <section className="component-yaml">
        <header>
          <h2>YAML</h2>
          <p>Clic en un componente del grafo para ver los YAML vinculados.</p>
        </header>
      </section>
    );
  }

  if (!component) {
    return (
      <section className="component-yaml">
        <header>
          <h2>YAML</h2>
          <p>Ese componente no está en el YAML de despliegue ni en los charts del template.</p>
        </header>
      </section>
    );
  }

  const blocks: YamlBlock[] = [
    {
      id: "component",
      path: cluster.deployment?.path ?? cluster.template_path ?? cluster.path,
      body: componentDetailYaml(
        component as unknown as Record<string, unknown>,
        (cluster.deployment?.inputs ?? []) as unknown as Array<Record<string, unknown>>,
      ),
    },
  ];

  if (component.release) {
    const valuesPath = values?.path || `values/${component.release}.yaml`;
    let body = "Cargando values…";
    if (valuesError) body = valuesError;
    else if (values?.missing) body = values.error || "Este release no declara values.";
    else if (values?.error) body = values.error;
    else if (values) body = toYaml(values.values ?? {});
    blocks.push({ id: "values", path: valuesPath, body });
  }

  const fileInputs = (cluster.deployment?.inputs ?? []).filter((item) => {
    const ids = component.inputs ?? [];
    return ids.includes(item.id) && Boolean(item.path);
  });

  return (
    <section className="component-yaml">
      <header>
        <h2>YAML · {component.id}</h2>
        <p>Archivos vinculados al componente. El detalle de la ficha queda al costado.</p>
      </header>
      {blocks.map((block) => (
        <article key={block.id} className="component-yaml-block">
          <h3>{block.path}</h3>
          <pre className="detail-yaml">{block.body}</pre>
        </article>
      ))}
      {fileInputs.length ? (
        <p className="muted component-yaml-inputs">
          Entradas de archivo:{" "}
          {fileInputs.map((item, index) => (
            <span key={item.id}>
              {index > 0 ? " · " : ""}
              <span className="mono">{item.path}</span>
            </span>
          ))}
        </p>
      ) : null}
    </section>
  );
}
