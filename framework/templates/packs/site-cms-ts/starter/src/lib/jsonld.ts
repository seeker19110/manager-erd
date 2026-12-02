// Dữ liệu có cấu trúc (FE-RENDER-019): trang chủ Organization + WebSite, bài viết NewsArticle, trang con BreadcrumbList.
// Mọi giá trị lấy từ cùng dữ liệu đang hiển thị trên trang, không đánh dấu nội dung người đọc không thấy.

export type JsonLd = Record<string, unknown>;

export interface Crumb {
  name: string;
  path: string;
}

export interface Article {
  title: string;
  description: string;
  date: Date;
  updated: Date;
  path: string;
}

export function absolute(site: string, path: string): string {
  return new URL(path, site).href;
}

export function organization(name: string, site: string): JsonLd {
  return { "@context": "https://schema.org", "@type": "Organization", name, url: absolute(site, "/") };
}

export function website(name: string, site: string): JsonLd {
  return { "@context": "https://schema.org", "@type": "WebSite", name, url: absolute(site, "/") };
}

export function breadcrumbs(site: string, crumbs: readonly Crumb[]): JsonLd {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: crumbs.map((c, i) => ({
      "@type": "ListItem",
      position: i + 1,
      name: c.name,
      item: absolute(site, c.path),
    })),
  };
}

export function newsArticle(site: string, publisher: string, a: Article): JsonLd {
  return {
    "@context": "https://schema.org",
    "@type": "NewsArticle",
    headline: a.title,
    description: a.description,
    datePublished: a.date.toISOString(),
    dateModified: a.updated.toISOString(),
    mainEntityOfPage: absolute(site, a.path),
    publisher: { "@type": "Organization", name: publisher, url: absolute(site, "/") },
  };
}

// Nhúng JSON vào <script type="application/ld+json">: thoát `<`, `>`, `&` và U+2028/U+2029 để chuỗi trong dữ liệu
// (vd. tiêu đề có `</script>`) không đóng thẻ sớm hay mở đường XSS.
export function serialize(data: JsonLd | readonly JsonLd[]): string {
  return JSON.stringify(data)
    .replaceAll("<", "\\u003c")
    .replaceAll(">", "\\u003e")
    .replaceAll("&", "\\u0026")
    .replaceAll("\u2028", "\\u2028")
    .replaceAll("\u2029", "\\u2029");
}
