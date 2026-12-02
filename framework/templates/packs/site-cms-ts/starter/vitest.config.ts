import { defineConfig } from "vitest/config";

// test/build.test.ts dựng site thật một lần (astro build vào thư mục tạm) rồi đọc HTML/CSS/sitemap; các test còn lại
// là đơn vị. Không cần mạng hay dịch vụ ngoài: proxy OAuth được thử bằng fetch giả.
export default defineConfig({
  test: {
    include: ["test/**/*.test.ts"],
    testTimeout: 30_000,
    hookTimeout: 180_000,
  },
});
