import { createServer } from "node:http";
import { createHandler, loadConfig } from "./proxy.ts";

// Chạy: `pnpm auth` sau reverse proxy có TLS (cookie `__Host-` cần HTTPS). Biến môi trường: OAUTH_CLIENT_ID,
// OAUTH_CLIENT_SECRET (kho bí mật của nơi chạy, không commit), SITE_ORIGIN, ADMIN_USERS; tuỳ chọn AUTH_PORT,
// AUTH_HOST, AUTH_RATE_LIMIT, AUTH_TRUST_PROXY=1. Callback URL đăng ký ở OAuth App: https://<proxy>/callback.
const handler = createHandler(loadConfig(process.env));
const port = Number(process.env.AUTH_PORT ?? "8787");
const host = process.env.AUTH_HOST ?? "127.0.0.1";

createServer((req, res) => {
  void handler(req, res);
}).listen(port, host, () => {
  console.log(`auth proxy: http://${host}:${port}`);
});
