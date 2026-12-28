/** Serializa un valor JSON a YAML de bloque, para el panel YAML del despliegue. */

const PLAIN = /^[A-Za-z0-9_./:@+-]+$/;

function needsQuote(text: string): boolean {
  if (!text) return true;
  if (!PLAIN.test(text)) return true;
  if (text === "true" || text === "false" || text === "null" || text === "~") return true;
  if (/^[-+]?\d+(\.\d+)?$/.test(text)) return true;
  return false;
}

function scalar(value: string | number | boolean | null): string {
  if (value === null) return "null";
  if (typeof value === "boolean" || typeof value === "number") return String(value);
  if (!needsQuote(value)) return value;
  return JSON.stringify(value);
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

export function toYaml(value: unknown, indent = 0): string {
  const pad = "  ".repeat(indent);
  if (value === undefined) return `${pad}null\n`;
  if (value === null || typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return `${pad}${scalar(value)}\n`;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return `${pad}[]\n`;
    return value
      .map((item) => {
        if (item === null || typeof item !== "object") {
          return `${pad}- ${scalar(item as string | number | boolean | null)}\n`;
        }
        const nested = toYaml(item, indent + 1).replace(/\n$/, "");
        const lines = nested.split("\n");
        const first = lines[0]?.replace(/^\s+/, "") ?? "";
        const rest = lines.slice(1).map((line) => `${pad}  ${line.replace(/^\s+/, "")}`);
        return [`${pad}- ${first}`, ...rest].join("\n") + "\n";
      })
      .join("");
  }
  if (isPlainObject(value)) {
    const keys = Object.keys(value);
    if (keys.length === 0) return `${pad}{}\n`;
    return keys
      .map((key) => {
        const item = value[key];
        if (item === null || typeof item !== "object") {
          return `${pad}${key}: ${scalar(item as string | number | boolean | null)}\n`;
        }
        return `${pad}${key}:\n${toYaml(item, indent + 1)}`;
      })
      .join("");
  }
  return `${pad}${scalar(String(value))}\n`;
}

export function compactRecord(value: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [key, item] of Object.entries(value)) {
    if (item === null || item === undefined || item === "") continue;
    if (Array.isArray(item) && item.length === 0) continue;
    out[key] = item;
  }
  return out;
}

export function componentDetailYaml(
  component: Record<string, unknown>,
  declaredInputs: Array<Record<string, unknown>> = [],
): string {
  const body = compactRecord(component);
  const ids = Array.isArray(component.inputs) ? component.inputs.map(String) : [];
  const inputs = declaredInputs
    .filter((item) => ids.includes(String(item.id ?? "")))
    .map((item) => compactRecord(item));
  if (inputs.length === 0) return toYaml(body);
  return toYaml({ component: body, inputs });
}
