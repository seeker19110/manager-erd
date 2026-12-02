import type { APIRoute } from "astro";
import { SITE } from "../site.ts";

// Không `Disallow` /admin/ (FE-RENDER-019): trang quản trị tự khai `noindex`, chặn ở robots.txt làm bot không đọc được
// thẻ đó và URL vẫn có thể vào chỉ mục.
export const GET: APIRoute = () =>
  new Response(`User-agent: *\nAllow: /\n\nSitemap: ${new URL("/sitemap-index.xml", SITE.url).href}\n`, {
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
