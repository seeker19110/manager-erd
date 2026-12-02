import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { frontmatterDate, isDraft, lastmodFor, newsLastmod } from "../src/lib/lastmod.ts";

describe("lastmod sitemap", () => {
  it("đọc `updated` trong frontmatter, có hoặc không nháy", () => {
    expect(frontmatterDate("---\nupdated: 2026-01-02T03:04:05.000Z\n---\nx")?.toISOString()).toBe(
      "2026-01-02T03:04:05.000Z",
    );
    expect(frontmatterDate("---\r\nupdated: '2026-01-02'\r\n---\r\n")?.toISOString()).toBe("2026-01-02T00:00:00.000Z");
  });

  it("thiếu frontmatter, thiếu trường hoặc ngày hỏng → null", () => {
    expect(frontmatterDate("không có frontmatter")).toBeNull();
    expect(frontmatterDate("---\ntitle: a\n---\n")).toBeNull();
    expect(frontmatterDate("---\nupdated: không-phải-ngày\n---\n")).toBeNull();
    expect(frontmatterDate("---\ntitle: a\n---\nupdated: 2026-01-01\n")).toBeNull();
  });

  it("isDraft chỉ đọc frontmatter", () => {
    expect(isDraft("---\ndraft: true\n---\n")).toBe(true);
    expect(isDraft("---\ndraft: false\n---\n")).toBe(false);
    expect(isDraft("---\ntitle: a\n---\ndraft: true\n")).toBe(false);
    expect(isDraft("không frontmatter")).toBe(false);
  });

  it("map theo tên tệp, bỏ tệp không phải .md, tệp thiếu ngày và bản nháp", () => {
    const dir = mkdtempSync(join(tmpdir(), "lastmod-"));
    try {
      writeFileSync(join(dir, "a.md"), "---\nupdated: 2026-01-01\n---\n");
      writeFileSync(join(dir, "b.md"), "---\ntitle: x\n---\n");
      writeFileSync(join(dir, "c.txt"), "---\nupdated: 2026-01-01\n---\n");
      writeFileSync(join(dir, "d.md"), "---\nupdated: 2026-02-01\n---\n");
      writeFileSync(join(dir, "e.markdown"), "---\nupdated: 2026-03-01\n---\n");
      writeFileSync(join(dir, "f.md"), "---\nupdated: 2026-04-01\ndraft: true\n---\n");
      const dates = newsLastmod(dir);
      expect([...dates.keys()].sort()).toEqual(["a", "d"]);
      expect(lastmodFor("https://example.com/news/d/", dates)?.toISOString()).toBe("2026-02-01T00:00:00.000Z");
      expect(lastmodFor("https://example.com/news/a/", dates)?.toISOString()).toBe("2026-01-01T00:00:00.000Z");
      expect(lastmodFor("https://example.com/news/khong-co/", dates)).toBeUndefined();
      expect(lastmodFor("https://example.com/news/", dates)?.toISOString()).toBe("2026-02-01T00:00:00.000Z");
      expect(lastmodFor("https://example.com/", dates)).toBeUndefined();
      expect(lastmodFor("https://example.com/news/", new Map())).toBeUndefined();
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
