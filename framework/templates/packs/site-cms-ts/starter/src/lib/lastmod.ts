import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

// `lastmod` của sitemap là ngày nội dung đổi thật (FE-RENDER-020), lấy từ trường `updated` (Decap ghi khi sửa bài),
// không phải ngày build. Đọc thẳng frontmatter vì cấu hình sitemap chạy trước lớp content của Astro.

// Bài viết là `.md` (đuôi duy nhất lớp content của Astro nhận cho Markdown; Decap ghi cùng đuôi).
export const NEWS_PATTERN = "*.md";
const NEWS_FILE = /^(.+)\.md$/;

const UPDATED = /^updated:\s*["']?([^"'\n]+?)["']?\s*$/m;

export function frontmatterDate(markdown: string): Date | null {
  const head = /^---\r?\n([\s\S]*?)\r?\n---/.exec(markdown)?.[1];
  const raw = head === undefined ? undefined : UPDATED.exec(head)?.[1];
  if (raw === undefined) return null;
  const date = new Date(raw);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function isDraft(markdown: string): boolean {
  const head = /^---\r?\n([\s\S]*?)\r?\n---/.exec(markdown)?.[1] ?? "";
  return /^draft:\s*true\s*$/m.test(head);
}

// Khoá = tên tệp không đuôi = đoạn cuối URL bài (`/news/<khoá>/`).
export function newsLastmod(dir: string): Map<string, Date> {
  const out = new Map<string, Date>();
  for (const name of readdirSync(dir)) {
    const slug = NEWS_FILE.exec(name)?.[1];
    if (slug === undefined) continue;
    const text = readFileSync(join(dir, name), "utf8");
    const date = frontmatterDate(text);
    if (date !== null && !isDraft(text)) out.set(slug, date); // bản nháp không có trang, không đẩy lastmod /news/
  }
  return out;
}

export function lastmodFor(url: string, dates: ReadonlyMap<string, Date>): Date | undefined {
  const path = new URL(url).pathname;
  const slug = /^\/news\/([^/]+)\/$/.exec(path)?.[1];
  if (slug !== undefined) return dates.get(slug);
  if (path === "/news/" && dates.size > 0) return new Date(Math.max(...[...dates.values()].map((d) => d.getTime())));
  return undefined;
}
