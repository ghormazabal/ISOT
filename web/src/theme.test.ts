import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { parseTheme, resolveTheme, THEME_KEY } from "./theme.ts";

describe("tema", () => {
  it("acepta solo light y dark", () => {
    assert.equal(parseTheme("light"), "light");
    assert.equal(parseTheme("dark"), "dark");
    assert.equal(parseTheme("auto"), null);
    assert.equal(parseTheme(""), null);
  });

  it("la preferencia guardada gana al sistema", () => {
    assert.equal(resolveTheme("light", false), "light");
    assert.equal(resolveTheme("dark", true), "dark");
  });

  it("sin preferencia usa el sistema", () => {
    assert.equal(resolveTheme(null, true), "light");
    assert.equal(resolveTheme("nope", false), "dark");
  });

  it("la clave de almacenamiento es estable", () => {
    assert.equal(THEME_KEY, "isot.theme");
  });
});
