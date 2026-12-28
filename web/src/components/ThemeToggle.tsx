import { useEffect, useState } from "react";

import { currentTheme, subscribeTheme, toggleTheme, type Theme } from "../theme";

export function useTheme(): Theme {
  const [theme, setTheme] = useState<Theme>(() => currentTheme());
  useEffect(() => subscribeTheme(() => setTheme(currentTheme())), []);
  return theme;
}

/** Interruptor Claro/Oscuro de la barra. */
export function ThemeToggle() {
  const theme = useTheme();
  const next = theme === "dark" ? "claro" : "oscuro";
  return (
    <button
      type="button"
      id="theme-toggle"
      className="theme-toggle"
      aria-pressed={theme === "light"}
      title={`Cambiar a tema ${next}`}
      onClick={() => toggleTheme(theme)}
    >
      {theme === "dark" ? "Claro" : "Oscuro"}
    </button>
  );
}
