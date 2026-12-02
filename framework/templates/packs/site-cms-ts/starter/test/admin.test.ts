import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Trang quản trị Decap: thêm/sửa/xoá tin là cấu hình collection; test ghim các điểm an toàn và khớp schema site.
const config = readFileSync("public/admin/config.yml", "utf8").replace(/^\s*#.*$/gm, ""); // chỉ khoá thật
const index = readFileSync("public/admin/index.html", "utf8");
const schema = readFileSync("src/content.config.ts", "utf8");

const DECAP = /https:\/\/unpkg\.com\/decap-cms@(\d+\.\d+\.\d+)\/dist\/decap-cms\.js/g;

function collection(name: string): string {
  const start = config.indexOf(`  - name: ${name}\n`);
  expect(start, `collection ${name}`).toBeGreaterThan(-1);
  const next = config.indexOf("\n  - name:", start + 1);
  return config.slice(start, next < 0 ? undefined : next);
}

describe("Decap: collection tin tức", () => {
  it("cho thêm, sửa, xoá tin trong đúng thư mục nội dung của site", () => {
    const news = collection("news");
    expect(news).toMatch(/^\s+create: true$/m);
    expect(news).toMatch(/^\s+delete: true$/m);
    expect(news).toMatch(/^\s+folder: src\/content\/news$/m);
    expect(news).toMatch(/^\s+extension: md$/m);
    expect(schema).toContain("base: SITE.newsDir");
    expect(readFileSync("src/site.ts", "utf8")).toContain('"src/content/news"');
  });

  it("trường của Decap khớp schema của site (thêm body)", () => {
    const block = collection("news").split(/^\s+fields:$/m)[1] ?? "";
    const fields = [...block.matchAll(/\bname: (\w+),/g)].map((m) => m[1]);
    const zod = [...schema.matchAll(/^\s{4}(\w+): z\./gm)].map((m) => m[1]);
    expect(fields).toEqual([...zod, "body"]);
  });

  it("tên tệp bài chỉ ASCII (khớp khoá lastmod của sitemap)", () => {
    expect(config).toMatch(/^slug:\n\s+encoding: ascii\n\s+clean_accents: true$/m);
  });
});

describe("Decap: bề mặt tấn công", () => {
  it("tắt preview (Decap render HTML chưa lọc ở đó)", () => {
    expect(config).toMatch(/^editor:\n\s+preview: false$/m);
  });

  it("backend GitHub qua proxy OAuth tự host; không secret, không host thật", () => {
    expect(config).toMatch(/^\s+name: github$/m);
    expect(config).toMatch(/^\s+auth_endpoint: auth$/m);
    expect(config).toMatch(/^\s+base_url: https:\/\/auth\.example\.com$/m);
    expect(config).not.toMatch(/secret|client_id|token/i);
    expect(config).not.toMatch(/local_backend|decap-server/);
  });

  it("script Decap ghim đúng bản, có SRI, CSP chỉ cho đúng tệp đó; không script nội tuyến", () => {
    const urls = [...index.matchAll(DECAP)];
    expect(urls.length).toBe(2); // CSP + thẻ script
    expect(new Set(urls.map((m) => m[0])).size).toBe(1);
    expect(index).toMatch(/integrity="sha384-[A-Za-z0-9+/]{64}"/);
    expect(index).toContain('crossorigin="anonymous"');
    expect(index).not.toMatch(/<script(?![^>]*\bsrc=)[^>]*>/);
    const csp = /http-equiv="Content-Security-Policy"\s+content="([^"]+)"/.exec(index)?.[1] ?? "";
    expect(csp).toMatch(/script-src https:\/\/unpkg\.com\/decap-cms@[\d.]+\/dist\/decap-cms\.js;/);
    expect(csp).not.toMatch(/unsafe-eval|script-src[^;]*unsafe-inline/);
    expect(csp).toContain("object-src 'none'");
  });

  it("trang quản trị noindex", () => {
    expect(index).toMatch(/<meta name="robots" content="noindex, nofollow" \/>/);
  });
});
