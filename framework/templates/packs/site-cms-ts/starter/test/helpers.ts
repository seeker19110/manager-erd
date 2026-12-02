import { readdirSync } from "node:fs";
import { join } from "node:path";

export function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)],
  );
}

export function jsonLdBlocks(html: string): unknown[] {
  const found = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)];
  return found.flatMap((m) => {
    const data: unknown = JSON.parse(m[1] ?? "");
    return Array.isArray(data) ? data : [data];
  });
}

export function textOf(html: string, tag: string): string | undefined {
  const m = new RegExp(`<${tag}[^>]*>([\\s\\S]*?)</${tag}>`).exec(html);
  return m?.[1]?.replace(/<[^>]+>/g, "").trim();
}

export function attr(html: string, pattern: RegExp): string | undefined {
  return pattern.exec(html)?.[1];
}
