// Thông tin site dùng chung cho trang, JSON-LD, sitemap và robots. Đổi tên/mô tả theo khách; URL thật đặt qua biến
// môi trường SITE_URL lúc build (không ghi vào mã). Mặc định là tên miền dành riêng cho ví dụ (RFC 2606).
export const SITE = {
  name: "Công ty Mẫu",
  description: "Site giới thiệu công ty kèm tin tức, dựng tĩnh.",
  locale: "vi",
  url: process.env.SITE_URL ?? "https://example.com",
  newsDir: process.env.NEWS_DIR ?? "src/content/news",
} as const;
