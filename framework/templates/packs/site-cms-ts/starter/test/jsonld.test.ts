import { describe, expect, it } from "vitest";
import { breadcrumbs, newsArticle, organization, serialize, website } from "../src/lib/jsonld.ts";

const SITE = "https://example.com";

describe("JSON-LD", () => {
  it("serialize thoát ký tự có thể đóng thẻ script", () => {
    const out = serialize({ name: "</script><script>alert(1)</script> & \u2028\u2029" });
    expect(out).not.toMatch(/[<>&\u2028\u2029]/);
    expect(JSON.parse(out)).toEqual({ name: "</script><script>alert(1)</script> & \u2028\u2029" });
  });

  it("Organization/WebSite có name và url tuyệt đối", () => {
    expect(organization("A", SITE)).toEqual({
      "@context": "https://schema.org",
      "@type": "Organization",
      name: "A",
      url: "https://example.com/",
    });
    expect(website("A", SITE)).toMatchObject({ "@type": "WebSite", name: "A", url: "https://example.com/" });
  });

  it("BreadcrumbList đánh position từ 1", () => {
    const data = breadcrumbs(SITE, [
      { name: "Trang chủ", path: "/" },
      { name: "Tin", path: "/news/" },
    ]);
    expect(data.itemListElement).toEqual([
      { "@type": "ListItem", position: 1, name: "Trang chủ", item: "https://example.com/" },
      { "@type": "ListItem", position: 2, name: "Tin", item: "https://example.com/news/" },
    ]);
  });

  it("NewsArticle mang ngày ISO và URL bài", () => {
    const data = newsArticle(SITE, "A", {
      title: "T",
      description: "D",
      date: new Date("2026-01-01T00:00:00Z"),
      updated: new Date("2026-01-02T00:00:00Z"),
      path: "/news/t/",
    });
    expect(data).toMatchObject({
      "@type": "NewsArticle",
      headline: "T",
      datePublished: "2026-01-01T00:00:00.000Z",
      dateModified: "2026-01-02T00:00:00.000Z",
      mainEntityOfPage: "https://example.com/news/t/",
      publisher: { "@type": "Organization", name: "A" },
    });
  });
});
