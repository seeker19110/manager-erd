import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { attr, jsonLdBlocks, textOf, walk } from "./helpers.ts";

// Dựng site thật một lần vào thư mục tạm, với tin mẫu + một bài độc (HTML/URL nguy hiểm) để kiểm lọc XSS đầu-cuối.
const SITE_URL = "https://site.example.org";
let work = "";
let out = "";
let news = "";
const pages = new Map<string, string>();

const XSS_POST = `---
title: Bài thử lọc HTML
description: Bài chứa HTML và liên kết nguy hiểm.
date: 2026-03-01T00:00:00.000Z
updated: 2026-03-02T00:00:00.000Z
---

<script>alert(1)</script>

<img src="x" onerror="alert(2)">

[bấm](javascript:alert(3)) và [an toàn](/news/)
`;

const POSTS: Record<string, string> = {
  "2026-01-15-ra-mat-website.md": `---
title: Ra mắt website mới
description: Website giới thiệu công ty chính thức hoạt động với chuyên mục tin tức.
date: 2026-01-15T08:00:00.000Z
updated: 2026-01-20T09:30:00.000Z
---

Website mới giới thiệu dịch vụ, đội ngũ và tin tức của công ty.
`,
  "2026-02-03-mo-van-phong.md": `---
title: Mở văn phòng đại diện
description: Công ty mở văn phòng đại diện thứ hai.
date: 2026-02-03T02:00:00.000Z
updated: 2026-02-03T02:00:00.000Z
---

Văn phòng mới phục vụ tư vấn khách hàng.
`,
  "2026-02-10-ban-nhap.md": `---
title: Bản nháp chưa đăng
description: Không được xuất hiện trên site.
date: 2026-02-10T00:00:00.000Z
updated: 2026-02-10T00:00:00.000Z
draft: true
---

Nháp.
`,
  "2026-03-01-xss.md": XSS_POST,
};

beforeAll(() => {
  work = mkdtempSync(join(tmpdir(), "site-build-"));
  out = join(work, "dist");
  news = join(work, "news");
  // Bài thật của dự án (src/content/news) có thể đổi bất cứ lúc nào; test dựng trên bộ bài cố định của chính nó.
  mkdirSync(news);
  for (const [name, body] of Object.entries(POSTS)) writeFileSync(join(news, name), body);
  execFileSync(process.execPath, ["node_modules/astro/bin/astro.mjs", "build", "--force", "--outDir", out], {
    env: { ...process.env, SITE_URL, NEWS_DIR: news, ASTRO_TELEMETRY_DISABLED: "1" },
    stdio: "pipe",
  });
  for (const file of walk(out).filter((f) => f.endsWith(".html"))) {
    pages.set(`/${relative(out, file)}`, readFileSync(file, "utf8"));
  }
});

afterAll(() => {
  if (work) rmSync(work, { recursive: true, force: true });
});

function page(path: string): string {
  const html = pages.get(path);
  if (html === undefined) throw new Error(`không có trang ${path}`);
  return html;
}

const publicPages = () => [...pages.entries()].filter(([p]) => !p.startsWith("/admin/"));

describe("build tĩnh", () => {
  it("dựng đủ trang chủ, danh sách tin và mỗi bài", () => {
    expect([...pages.keys()].sort()).toEqual([
      "/admin/index.html",
      "/index.html",
      "/news/2026-01-15-ra-mat-website/index.html",
      "/news/2026-02-03-mo-van-phong/index.html",
      "/news/2026-03-01-xss/index.html",
      "/news/index.html",
    ]);
  });

  it("CSP có ở mọi trang công khai, không cho script nội tuyến tuỳ ý", () => {
    for (const [path, html] of publicPages()) {
      const csp = attr(html, /<meta http-equiv="content-security-policy" content="([^"]+)"/i);
      expect(csp, path).toBeDefined();
      expect(csp).toContain("default-src 'self'");
      expect(csp).toContain("object-src 'none'");
      expect(csp).toMatch(/script-src 'self'( 'sha256-[A-Za-z0-9+/=]+')*;/);
      expect(csp).not.toContain("unsafe-inline");
    }
  });

  it("metadata SEO nằm trong HTML đầu: title, description, canonical, og", () => {
    for (const [path, html] of publicPages()) {
      const url = `${SITE_URL}${path.replace(/index\.html$/, "")}`;
      expect(attr(html, /<link rel="canonical" href="([^"]+)"/), path).toBe(url);
      expect(attr(html, /<meta property="og:url" content="([^"]+)"/), path).toBe(url);
      expect(textOf(html, "title"), path).toBeTruthy();
      expect(attr(html, /<meta name="description" content="([^"]+)"/), path).toBeTruthy();
    }
    const titles = publicPages().map(([, html]) => textOf(html, "title"));
    expect(new Set(titles).size).toBe(titles.length);
  });
});

describe("JSON-LD", () => {
  it("JSON-LD hợp lệ ở mọi trang công khai", () => {
    for (const [path, html] of publicPages()) {
      const blocks = jsonLdBlocks(html);
      expect(blocks.length, path).toBeGreaterThan(0);
      for (const b of blocks) expect(b, path).toMatchObject({ "@context": "https://schema.org" });
    }
  });

  it("trang chủ có Organization và WebSite với name, url", () => {
    const types = jsonLdBlocks(page("/index.html")) as Record<string, unknown>[];
    expect(types).toContainEqual(expect.objectContaining({ "@type": "Organization", url: `${SITE_URL}/` }));
    expect(types).toContainEqual(expect.objectContaining({ "@type": "WebSite", url: `${SITE_URL}/` }));
    const name = textOf(page("/index.html"), "h1");
    for (const t of types) expect(t.name).toBe(name);
  });

  it("bài viết: NewsArticle khớp tiêu đề và ngày hiển thị", () => {
    for (const [path, html] of publicPages().filter(([p]) => /^\/news\/[^/]+\/index\.html$/.test(p))) {
      const article = (jsonLdBlocks(html) as Record<string, unknown>[]).find((b) => b["@type"] === "NewsArticle");
      expect(article, path).toBeDefined();
      expect(article?.headline).toBe(textOf(html, "h1"));
      expect(article?.datePublished).toBe(attr(html, /<time datetime="([^"]+)"/));
      expect(article?.mainEntityOfPage).toBe(`${SITE_URL}${path.replace(/index\.html$/, "")}`);
    }
  });

  it("trang con có BreadcrumbList, position đánh từ 1 liên tiếp", () => {
    for (const [path, html] of publicPages().filter(([p]) => p !== "/index.html")) {
      const crumbs = (jsonLdBlocks(html) as Record<string, unknown>[]).find((b) => b["@type"] === "BreadcrumbList");
      const items = (crumbs?.itemListElement ?? []) as Record<string, unknown>[];
      expect(items.length, path).toBeGreaterThan(1);
      expect(items.map((i) => i.position)).toEqual(items.map((_, i) => i + 1));
      expect(items.at(-1)?.item).toBe(`${SITE_URL}${path.replace(/index\.html$/, "")}`);
    }
  });
});

describe("sitemap và robots", () => {
  const xml = () => readFileSync(join(out, "sitemap-0.xml"), "utf8");

  it("sitemap có mọi trang công khai, không có /admin, không priority/changefreq", () => {
    const locs = [...xml().matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]);
    const expected = publicPages().map(([p]) => `${SITE_URL}${p.replace(/index\.html$/, "")}`);
    expect(locs.sort()).toEqual(expected.sort());
    expect(xml()).not.toMatch(/<priority>|<changefreq>|\/admin\//);
    expect(readFileSync(join(out, "sitemap-index.xml"), "utf8")).toContain(`${SITE_URL}/sitemap-0.xml`);
  });

  it("lastmod mỗi bài là ngày `updated` của bài, không phải ngày build", () => {
    const entries = [...xml().matchAll(/<url><loc>([^<]+)<\/loc>(?:<lastmod>([^<]+)<\/lastmod>)?<\/url>/g)];
    const lastmod = new Map(entries.map((m) => [m[1], m[2]]));
    expect(lastmod.get(`${SITE_URL}/news/2026-01-15-ra-mat-website/`)).toBe("2026-01-20T09:30:00.000Z");
    expect(lastmod.get(`${SITE_URL}/news/2026-03-01-xss/`)).toBe("2026-03-02T00:00:00.000Z");
    expect(lastmod.get(`${SITE_URL}/news/`)).toBe("2026-03-02T00:00:00.000Z");
    expect(lastmod.get(`${SITE_URL}/`)).toBeUndefined();
  });

  it("robots.txt trỏ sitemap và không chặn /admin (trang tự noindex)", () => {
    const robots = readFileSync(join(out, "robots.txt"), "utf8");
    expect(robots).toContain(`Sitemap: ${SITE_URL}/sitemap-index.xml`);
    expect(robots).not.toMatch(/Disallow:\s*\/admin/);
    expect(page("/admin/index.html")).toMatch(/<meta name="robots" content="noindex/);
  });
});

describe("lọc HTML bài viết", () => {
  it("bài độc không sinh thẻ script, thuộc tính on*, hay liên kết javascript:", () => {
    const html = page("/news/2026-03-01-xss/index.html");
    const body = html.slice(html.indexOf("<article>"));
    expect(body).not.toMatch(/<script|<img|<[a-z][^>]*\son\w+=|href="javascript:/i);
    expect(body).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
    expect(body).toContain('<a href="/news/">an toàn</a>');
  });
});

describe("reduced-motion trong CSS đã build", () => {
  it("mọi trang công khai mang khối prefers-reduced-motion đưa thời lượng về 0", () => {
    for (const [path, html] of publicPages()) {
      const block = /@media \(prefers-reduced-motion:\s*reduce\)\{:root\{([^}]*)\}/.exec(html)?.[1];
      expect(block, path).toBeDefined();
      expect(block).toMatch(/--motion-duration-slow:0m?s/);
      expect(block).toMatch(/--motion-distance:0(rem|px)?/);
    }
  });
});
