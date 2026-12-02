import { markdownToHtml } from "satteri";
import { describe, expect, it } from "vitest";
import { safeUrl, sanitizeHtml } from "../src/lib/sanitize.ts";

const render = (md: string) => markdownToHtml(md, { hastPlugins: [sanitizeHtml] }).html;

describe("lọc HTML bài viết", () => {
  it("HTML thô thành chữ, không thành thẻ", () => {
    for (const md of [
      "<script>alert(1)</script>",
      '<img src="x" onerror="alert(1)">',
      'Chữ <span onclick="alert(1)">x</span> giữa dòng',
      '<iframe src="https://evil.example"></iframe>',
      "<svg><script>alert(1)</script></svg>",
    ]) {
      const html = render(md);
      expect(html, md).not.toMatch(/<(script|img|span|iframe|svg)\b/i);
      expect(html, md).toContain("&lt;");
    }
  });

  it("liên kết và ảnh có scheme nguy hiểm bị bỏ địa chỉ", () => {
    for (const md of [
      "[x](javascript:alert(1))",
      "[x](JavaScript:alert(1))",
      "[x](&#106;avascript:alert(1))",
      "[x](vbscript:msgbox(1))",
      "[x](data:text/html,<script>alert(1)</script>)",
      "![x](javascript:alert(1))",
      "![x](data:image/svg+xml,<svg onload=alert(1)>)",
      "[x](//evil.example/path)",
    ]) {
      expect(render(md), md).not.toMatch(/(href|src)="[^"]*"/);
    }
  });

  it("giữ liên kết an toàn", () => {
    expect(render("[a](/news/)")).toContain('<a href="/news/">a</a>');
    expect(render("[a](https://example.com/x?y=1)")).toContain('href="https://example.com/x?y=1"');
    expect(render("[a](mailto:lienhe@example.com)")).toContain('href="mailto:lienhe@example.com"');
    expect(render("[a](#muc)")).toContain('href="#muc"');
    expect(render("![anh](/images/news/a.jpg)")).toContain('src="/images/news/a.jpg"');
    expect(render("**đậm** và `mã`")).toContain("<strong>đậm</strong>");
    // %0A không được giải mã khi trình duyệt đọc scheme: thành đường dẫn tương đối, vô hại.
    expect(render("[x](java%0Ascript:alert(1))")).toContain('href="java%0Ascript:alert(1)"');
  });

  it("safeUrl: ca biên", () => {
    expect(safeUrl(undefined)).toBeNull();
    expect(safeUrl(42)).toBeNull();
    expect(safeUrl("")).toBe("");
    expect(safeUrl(" java\tscript:alert(1)")).toBeNull();
    expect(safeUrl("\u0000javascript:alert(1)")).toBeNull();
    expect(safeUrl("tel:+84000000000")).toBe("tel:+84000000000");
    expect(safeUrl("mailto:a@example.com", new Set(["https"]))).toBeNull();
    expect(safeUrl("tệp/ảnh.png")).toBe("tệp/ảnh.png");
  });
});
