import { useEffect, useState } from "react";

import { api } from "../api";
import { findDeployComponent } from "../deployGraph";
import { configFilesFor } from "../ficha";
import type { ChartMeta, ClusterConfigFile, ClusterDetail } from "../types";
import { componentDetailYaml } from "../yamlDump";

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
  const mapped = configFilesFor(cluster.config_files, componentId) as ClusterConfigFile[];
  const [blocks, setBlocks] = useState<YamlBlock[]>([]);

  useEffect(() => {
    let cancelled = false;
    const next: YamlBlock[] = [];
    if (component) {
      next.push({
        id: "component",
        path: cluster.deployment?.path ?? cluster.template_path ?? cluster.path,
        body: componentDetailYaml(
          component as unknown as Record<string, unknown>,
          (cluster.deployment?.inputs ?? []) as unknown as Array<Record<string, unknown>>,
        ),
      });
    }
    setBlocks(next);

    const paths = mapped.filter((item) => item.readable).map((item) => item.path);
    const unique = [...new Set(paths)].slice(0, 12);
    Promise.all(
      unique.map(async (path) => {
        try {
          const payload = await api.repoFile(path);
          return { id: path, path, body: payload.text };
        } catch (err) {
          return { id: path, path, body: err instanceof Error ? err.message : "no se pudo leer" };
        }
      }),
    ).then((loaded) => {
      if (!cancelled) setBlocks([...next, ...loaded]);
    });
    return () => {
      cancelled = true;
    };
  }, [cluster, componentId, component?.id, mapped.map((item) => item.path).join("|")]);

  if (componentId && !component) {
    return (
      <section className="component-yaml">
        <header>
          <h2>YAML</h2>
          <p>Ese componente no está en el YAML de despliegue ni en los charts del template.</p>
        </header>
      </section>
    );
  }

  const missing = mapped.filter((item) => !item.exists);

  return (
    <section className="component-yaml">
      <header>
        <h2>{component ? `YAML · ${component.id}` : `YAML · ${cluster.name}`}</h2>
        <p>
          {component
            ? "Archivos de configuración vinculados a este componente."
            : "YAML de configuración del estado deseado del clúster. Clic en un componente para acotar."}
        </p>
      </header>
      {blocks.map((block) => (
        <article key={block.id} className="component-yaml-block">
          <h3>{block.path}</h3>
          <pre className="detail-yaml">{block.body}</pre>
        </article>
      ))}
      {mapped.length === 0 ? <p className="muted">Este clúster no tiene YAML de configuración mapeados.</p> : null}
      {missing.length ? (
        <p className="muted component-yaml-inputs">
          Faltan: {missing.map((item) => item.path).join(" · ")}
        </p>
      ) : null}
    </section>
  );
}
