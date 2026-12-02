import { defineCollection } from "astro:content";
import { glob } from "astro/loaders";
import { z } from "astro/zod";
import { NEWS_PATTERN } from "./lib/lastmod.ts";
import { SITE } from "./site.ts";

// Tin tức là tệp Markdown trong git (Decap ghi vào cùng thư mục — public/admin/config.yml). Trường khớp cấu hình
// Decap; đổi một bên phải đổi bên kia (test/admin.test.ts ghim).
const news = defineCollection({
  loader: glob({ pattern: NEWS_PATTERN, base: SITE.newsDir }),
  schema: z.object({
    title: z.string().min(1).max(120),
    description: z.string().min(1).max(200),
    date: z.coerce.date(),
    updated: z.coerce.date(),
    draft: z.boolean().default(false),
  }),
});

export const collections = { news };
