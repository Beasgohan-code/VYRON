import { describe, expect, it } from "vitest";

/* eslint-disable @typescript-eslint/no-explicit-any */
/* The build type-checks this file without @types/node, so the two node globals
   it needs are declared right here rather than pulling a dependency in for a
   test. */
declare const process: { cwd(): string };
declare const require: (id: string) => any;

/* Read from disk rather than `styles.css?raw`: the Vite config sets
   `test.css: false`, so an imported stylesheet arrives as an empty string and
   every assertion below would pass vacuously. */
const { readFileSync } = require("node:fs") as { readFileSync: (path: string, encoding: string) => string };
const { join } = require("node:path") as { join: (...parts: string[]) => string };
const sheet = readFileSync(join(process.cwd(), "src/styles.css"), "utf8");
const css = sheet.replace(/\/\*[\s\S]*?\*\//g, "");

interface Rule {
  /** The at-rule chain this rule lives under, e.g. ["@media (max-width: 620px)"]. */
  context: string[];
  selectors: string[];
  body: string;
}

/**
 * A stylesheet, flattened into rules that remember their at-rule context.
 *
 * The context matters: `.dock` at the top level and `.dock` inside a 620 px
 * media query is a responsive override, not rot — but the same selector twice
 * in the *same* context is invisible duplication, because only the last one is
 * ever applied.
 */
function parse(source: string, context: string[] = []): Rule[] {
  const rules: Rule[] = [];
  let index = 0;
  while (index < source.length) {
    const brace = source.indexOf("{", index);
    if (brace < 0) break;
    const header = source.slice(index, brace).trim();
    let depth = 1;
    let cursor = brace + 1;
    while (cursor < source.length && depth > 0) {
      if (source[cursor] === "{") depth += 1;
      if (source[cursor] === "}") depth -= 1;
      cursor += 1;
    }
    const body = source.slice(brace + 1, cursor - 1);
    if (header.startsWith("@")) {
      if (/^@(media|supports)/.test(header)) rules.push(...parse(body, [...context, header]));
      // @keyframes and @font-face hold no selectors worth checking
    } else {
      const selectors = header.split(",").map((part) => part.trim()).filter(Boolean);
      if (selectors.length) rules.push({ context, selectors, body });
    }
    index = cursor;
  }
  return rules;
}

const rules = parse(css);
const topLevel = rules.filter((rule) => rule.context.length === 0);

function tokensIn(body: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const match of body.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/gi)) {
    out[match[1]] = match[2].trim();
  }
  return out;
}

describe("the stylesheet", () => {
  it("has one top-level token block, so there is one authority per variable", () => {
    const roots = topLevel.filter((rule) => rule.selectors.includes(":root"));
    expect(roots).toHaveLength(1);
  });

  it("never declares the same selector twice in the same at-rule context", () => {
    /* Appending a second `.dock {…}` at the end of the file is how this sheet
       grew five layers: the browser applied only the last one and the earlier
       declarations silently stopped existing. */
    const counts = new Map<string, number>();
    for (const rule of rules) {
      for (const selector of rule.selectors) {
        const key = `${rule.context.join(" › ")} ‖ ${selector}`;
        counts.set(key, (counts.get(key) ?? 0) + 1);
      }
    }
    const duplicated = [...counts.entries()].filter(([, count]) => count > 1).map(([key]) => key);
    expect(duplicated).toEqual([]);
  });

  it("keeps every tinted colour's hex and channels in agreement", () => {
    /* The bug this was written for: the last `:root` set `--accent` to mint
       while `--accent-rgb` stayed violet, so every tinted surface used the
       *previous* accent while every accent fill used the new one. */
    const root = topLevel.find((rule) => rule.selectors.includes(":root"))!;
    const tokens = tokensIn(root.body);
    for (const name of ["accent", "accent-2", "bg", "bg-elev", "text", "muted", "dim", "ok", "warn", "error"]) {
      const hex = tokens[`--${name}`];
      const channels = tokens[`--${name}-rgb`];
      expect(hex, `--${name} is defined`).toMatch(/^#[0-9a-f]{6}$/i);
      expect(channels, `--${name}-rgb is defined`).toMatch(/^\d{1,3}, \d{1,3}, \d{1,3}$/);
      const expected = [1, 3, 5].map((offset) => parseInt(hex.slice(offset, offset + 2), 16));
      const actual = channels.split(",").map((value) => Number(value.trim()));
      expect(actual, `--${name}-rgb must describe --${name}`).toEqual(expected);
    }
  });

  it("keeps every accent preset self-consistent", () => {
    const presets = topLevel.filter((rule) =>
      rule.selectors.some((selector) => /^\[data-accent="[a-z]+"\]$/.test(selector))
    );
    expect(presets.length).toBeGreaterThan(3);
    for (const preset of presets) {
      const tokens = tokensIn(preset.body);
      const hex = tokens["--accent"]?.replace("#", "");
      expect(hex, `${preset.selectors[0]} sets --accent`).toMatch(/^[0-9a-f]{6}$/i);
      const channels = tokens["--accent-rgb"]?.split(",").map((value) => Number(value.trim()));
      expect(channels, `${preset.selectors[0]} sets --accent-rgb`).toHaveLength(3);
      expect(channels).toEqual([0, 2, 4].map((offset) => parseInt(hex!.slice(offset, offset + 2), 16)));
      expect(tokens["--accent-ink"], `${preset.selectors[0]} sets --accent-ink`).toBeTruthy();
    }
  });

  it("switches its own motion scale off when motion is reduced", () => {
    expect(css).toMatch(/--motion:\s*1/);
    expect(css).toMatch(/prefers-reduced-motion:\s*reduce/);
    expect(css).toMatch(/--motion:\s*0/);
  });

  it("is small enough to stay one file a person can read", () => {
    // A ceiling, not a target: the rewrite replaced ~3,800 lines of five layers.
    expect(sheet.split("\n").length).toBeLessThan(1400);
  });
});
