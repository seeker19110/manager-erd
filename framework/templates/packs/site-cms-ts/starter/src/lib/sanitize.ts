import { defineHastPlugin } from "satteri";

// Lọc HTML bài viết (XSS) ở bước Markdown → HTML lúc build. Người soạn tin là tài khoản có quyền ghi repo, nhưng tài
// khoản bị chiếm hay bài dán từ nguồn lạ vẫn không được chèn mã chạy trên site công khai:
//  - HTML thô trong Markdown (`<script>`, `<img onerror>`, `<iframe>`…) thành chữ hiển thị nguyên văn, không thành thẻ;
//  - liên kết/ảnh chỉ giữ địa chỉ tương đối hoặc scheme trong danh sách cho phép (`javascript:`, `data:`… bị bỏ).
// CSP của site (astro.config.ts) là lớp thứ hai, không thay lớp này.

const LINK_SCHEMES = new Set(["http", "https", "mailto", "tel"]);
const MEDIA_SCHEMES = new Set(["http", "https"]);

const SCHEME = /^([a-z][a-z0-9+.-]*):/;

// Trình duyệt bỏ ký tự điều khiển và khoảng trắng khi đọc scheme (`java\tscript:`), nên chuẩn hoá trước khi so.
function compactUrl(value: string): string {
  let out = "";
  for (const ch of value) {
    const code = ch.codePointAt(0) ?? 0;
    if (code > 0x20 && (code < 0x7f || code > 0x9f)) out += ch;
  }
  return out.toLowerCase();
}

export function safeUrl(value: unknown, allowed: ReadonlySet<string> = LINK_SCHEMES): string | null {
  if (typeof value !== "string") return null;
  const compact = compactUrl(value);
  const scheme = SCHEME.exec(compact);
  if (scheme === null) return compact.startsWith("//") ? null : value.trim();
  return allowed.has(scheme[1] ?? "") ? value.trim() : null;
}

export const sanitizeHtml = defineHastPlugin({
  name: "site-sanitize-html",
  raw(node) {
    return { type: "text", value: node.value };
  },
  element: {
    filter: ["a", "img"],
    visit(node, ctx) {
      const key = node.tagName === "a" ? "href" : "src";
      const url = safeUrl(node.properties[key], node.tagName === "a" ? LINK_SCHEMES : MEDIA_SCHEMES);
      ctx.setProperty(node, key, url ?? undefined);
    },
  },
});
