/** Tema claro/oscuro: preferencia guardada, si no la del sistema. */

export type Theme = "light" | "dark";

export const THEME_KEY = "isot.theme";

const listeners = new Set<() => void>();

export function parseTheme(value: string | null | undefined): Theme | null {
  return value === "light" || value === "dark" ? value : null;
}

export function resolveTheme(saved: string | null | undefined, prefersLight: boolean): Theme {
  return parseTheme(saved) ?? (prefersLight ? "light" : "dark");
}

export function systemPrefersLight(): boolean {
  try {
    return typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: light)").matches;
  } catch {
    return false;
  }
}

function localStore(): Storage | null {
  try {
    return typeof localStorage !== "undefined" ? localStorage : null;
  } catch {
    return null;
  }
}

export function loadTheme(store: Storage | null = localStore()): Theme {
  let saved: string | null = null;
  try {
    saved = store?.getItem(THEME_KEY) ?? null;
  } catch {
    saved = null;
  }
  return resolveTheme(saved, systemPrefersLight());
}

export function saveTheme(theme: Theme, store: Storage | null = localStore()): void {
  try {
    store?.setItem(THEME_KEY, theme);
  } catch {
    /* almacenamiento bloqueado: el tema sigue en esta sesión */
  }
}

export function currentTheme(): Theme {
  if (typeof document === "undefined") return "dark";
  return parseTheme(document.documentElement.dataset.theme) ?? loadTheme();
}

export function applyTheme(theme: Theme): void {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme;
  for (const listener of listeners) listener();
}

export function setTheme(theme: Theme): void {
  saveTheme(theme);
  applyTheme(theme);
}

export function toggleTheme(theme: Theme = currentTheme()): Theme {
  const next = theme === "dark" ? "light" : "dark";
  setTheme(next);
  return next;
}

export function subscribeTheme(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function cssVar(name: string, fallback: string): string {
  if (typeof document === "undefined") return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}
