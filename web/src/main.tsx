import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import Root from "./Root";
import { applyTheme, loadTheme } from "./theme";
import "./styles.css";

applyTheme(loadTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
