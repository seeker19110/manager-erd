import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { walk } from "./helpers.ts";

// UX-VISUAL-001/003 kiểm trên mã nguồn CSS (cả <style> trong .astro): thời lượng chỉ qua token, chỉ animate
// transform/opacity, khối reduced-motion tắt mọi token chuyển động. Kiểm trên trình duyệt thật (getAnimations) là
// việc của bộ E2E.

const TOKENS = "src/styles/tokens.css";
const sources = () => walk("src").filter((f) => f.endsWith(".css") || f.endsWith(".astro"));
const read = (f: string) => readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

function declarations(css: string, prop: RegExp): string[] {
  return [...css.matchAll(new RegExp(`(?:^|[;{\\s])(${prop.source})\\s*:\\s*([^;{}]+)`, "g"))].map(
    (m) => `${m[1]}: ${m[2]?.trim()}`,
  );
}

function reducedBlock(css: string): string {
  const start = css.indexOf("@media (prefers-reduced-motion: reduce)");
  if (start < 0) return "";
  let depth = 0;
  for (let i = css.indexOf("{", start); i < css.length; i++) {
    if (css[i] === "{") depth++;
    if (css[i] === "}" && --depth === 0) return css.slice(start, i + 1);
  }
  return "";
}

describe("token chuyển động", () => {
  it("khối reduced-motion đưa mọi token thời lượng và quãng dịch về 0", () => {
    const css = read(TOKENS);
    const tokens = [...css.matchAll(/(--motion-(?:duration-[\w-]+|distance))\s*:/g)].map((m) => m[1]);
    const block = reducedBlock(css);
    expect(block).not.toBe("");
    for (const token of new Set(tokens)) expect(block, token).toMatch(new RegExp(`${token}\\s*:\\s*0(ms|s|rem|px)?;`));
  });

  it("không thời lượng cứng ngoài tệp token", () => {
    for (const file of sources().filter((f) => f !== TOKENS)) {
      for (const decl of declarations(read(file), /animation(?:-duration)?|transition(?:-duration)?/)) {
        expect(decl, file).not.toMatch(/\b\d*\.?\d+m?s\b/);
      }
    }
  });

  it("chỉ animate transform/opacity, không `transition: all`", () => {
    for (const file of sources()) {
      const css = read(file);
      for (const decl of declarations(css, /transition(?:-property)?/)) {
        expect(decl, file).not.toMatch(/\ball\b/);
        const props = decl
          .split(":")[1]
          ?.split(",")
          .map((p) => p.trim().split(/\s+/)[0]);
        for (const p of props ?? []) expect(["transform", "opacity"], `${file}: ${decl}`).toContain(p);
      }
      for (const frames of css.matchAll(/@keyframes\s+[\w-]+\s*\{([\s\S]*?\})\s*\}/g)) {
        const props = [...(frames[1] ?? "").matchAll(/([\w-]+)\s*:/g)].map((m) => m[1]);
        for (const p of props) expect(["transform", "opacity"], file).toContain(p);
      }
    }
  });
});
