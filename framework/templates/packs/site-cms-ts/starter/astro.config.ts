import { satteri } from "@astrojs/markdown-satteri";
import sitemap from "@astrojs/sitemap";
import { defineConfig } from "astro/config";
import { lastmodFor, newsLastmod } from "./src/lib/lastmod.ts";
import { sanitizeHtml } from "./src/lib/sanitize.ts";
import { SITE } from "./src/site.ts";

const dates = newsLastmod(SITE.newsDir);

// Site công khai dựng tĩnh hoàn toàn (ADR-0109): không CSDL, không phiên người dùng. CSP bằng hash do Astro sinh cho
// mọi trang (`security.csp`); trang /admin là tệp tĩnh riêng trong public/admin với CSP của nó.
export default defineConfig({
  site: SITE.url,
  output: "static",
  trailingSlash: "always",
  integrations: [
    sitemap({
      filter: (page) => !new URL(page).pathname.startsWith("/admin/"),
      // Không priority/changefreq (Google bỏ qua); lastmod chỉ khi biết ngày nội dung đổi thật (FE-RENDER-020).
      serialize: (item) => {
        const lastmod = lastmodFor(item.url, dates);
        return lastmod === undefined ? { url: item.url } : { url: item.url, lastmod: lastmod.toISOString() };
      },
    }),
  ],
  // Không tô màu mã: Shiki chèn style nội tuyến, không hợp CSP hash. Cần tô màu thì dùng 'prism' + stylesheet riêng.
  markdown: { processor: satteri({ hastPlugins: [sanitizeHtml] }), syntaxHighlight: false },
  security: {
    csp: {
      directives: [
        "default-src 'self'",
        "img-src 'self' data:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
      ],
    },
  },
});
