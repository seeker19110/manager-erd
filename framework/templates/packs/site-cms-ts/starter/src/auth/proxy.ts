import { createHash, randomBytes, timingSafeEqual } from "node:crypto";
import type { IncomingMessage, ServerResponse } from "node:http";

// Proxy OAuth tự host cho Decap CMS (ADR-0109 §2–3): đổi `code` của GitHub lấy token và trao cho trang /admin qua
// postMessage. Lớp bảo vệ, mỗi lớp có test (test/auth.test.ts):
//  - CSRF (SEC-WEB-007): `state` ngẫu nhiên trong cookie `__Host-` (HttpOnly, Secure, SameSite=Lax), dùng một lần;
//    /callback thiếu hoặc lệch state → 403, không đổi code.
//  - Phân quyền: chỉ tài khoản trong ADMIN_USERS; token chỉ gửi tới đúng SITE_ORIGIN (không bao giờ `*`).
//  - MFA admin (BE-AUTH-013, giao cho git host): tài khoản chưa bật 2FA trên GitHub → 403.
//  - Giới hạn tần suất đăng nhập theo địa chỉ khách → 429.
// Không lưu token, không phiên: proxy không có trạng thái ngoài bộ đếm tần suất trong bộ nhớ.

export const PROVIDER = "github";
const STATE_COOKIE = "__Host-decap_state";
const STATE_TTL_SECONDS = 600;

export interface AuthConfig {
  clientId: string;
  clientSecret: string;
  siteOrigin: string;
  admins: ReadonlySet<string>;
  rateLimit: number;
  windowMs: number;
  trustProxy: boolean;
  authorizeUrl: string;
  tokenUrl: string;
  userUrl: string;
}

export interface AuthDeps {
  fetch: typeof fetch;
  now: () => number;
  newState: () => string;
}

const DEFAULT_DEPS: AuthDeps = {
  fetch: (input, init) => fetch(input, init),
  now: () => Date.now(),
  newState: () => randomBytes(32).toString("base64url"),
};

function required(env: NodeJS.ProcessEnv, name: string): string {
  const value = env[name]?.trim();
  if (!value) throw new Error(`thiếu biến môi trường ${name}`);
  return value;
}

// Thiếu cấu hình → không khởi động (đóng khi lỗi), không chạy với mặc định cho mọi người.
export function loadConfig(env: NodeJS.ProcessEnv): AuthConfig {
  const origin = new URL(required(env, "SITE_ORIGIN"));
  if (origin.origin !== required(env, "SITE_ORIGIN").replace(/\/$/, "")) {
    throw new Error("SITE_ORIGIN phải là origin (scheme://host[:port]), không có đường dẫn");
  }
  const admins = new Set(
    required(env, "ADMIN_USERS")
      .split(",")
      .map((u) => u.trim().toLowerCase())
      .filter((u) => u !== ""),
  );
  if (admins.size === 0) throw new Error("ADMIN_USERS rỗng");
  const rateLimit = Number(env.AUTH_RATE_LIMIT ?? "10");
  if (!Number.isInteger(rateLimit) || rateLimit < 1) throw new Error("AUTH_RATE_LIMIT phải là số nguyên ≥ 1");
  return {
    clientId: required(env, "OAUTH_CLIENT_ID"),
    clientSecret: required(env, "OAUTH_CLIENT_SECRET"),
    siteOrigin: origin.origin,
    admins,
    rateLimit,
    windowMs: 60_000,
    trustProxy: env.AUTH_TRUST_PROXY === "1",
    authorizeUrl: "https://github.com/login/oauth/authorize",
    tokenUrl: "https://github.com/login/oauth/access_token",
    userUrl: "https://api.github.com/user",
  };
}

// Trang trả về cửa sổ bật lên: script tĩnh (hash trong CSP), dữ liệu nằm ở thuộc tính data-* đã thoát.
// Giao thức Decap: gửi "authorizing:github" → chờ tin từ opener đúng origin → gửi kết quả về đúng origin.
export const POPUP_SCRIPT = `(() => {
  const el = document.getElementById("auth");
  const origin = el.dataset.origin;
  if (!window.opener) return;
  window.addEventListener("message", (event) => {
    if (event.origin !== origin) return;
    window.opener.postMessage(el.dataset.message, origin);
  });
  window.opener.postMessage("authorizing:${PROVIDER}", origin);
})();`;
const SCRIPT_HASH = `sha256-${createHash("sha256").update(POPUP_SCRIPT).digest("base64")}`;

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function baseHeaders(res: ServerResponse): void {
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Referrer-Policy", "no-referrer");
  res.setHeader("X-Frame-Options", "DENY");
  res.setHeader(
    "Content-Security-Policy",
    `default-src 'none'; script-src '${SCRIPT_HASH}'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
  );
}

function popup(res: ServerResponse, status: number, origin: string, message: string): void {
  res.statusCode = status;
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  res.end(
    `<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Đăng nhập</title></head><body>` +
      `<p id="auth" data-origin="${escapeHtml(origin)}" data-message="${escapeHtml(message)}">Đang hoàn tất đăng nhập…</p>` +
      `<script>${POPUP_SCRIPT}</script></body></html>`,
  );
}

function failure(res: ServerResponse, status: number, origin: string, reason: string): void {
  popup(res, status, origin, `authorization:${PROVIDER}:error:${JSON.stringify({ message: reason })}`);
}

function plain(res: ServerResponse, status: number, body: string): void {
  res.statusCode = status;
  res.setHeader("Content-Type", "text/plain; charset=utf-8");
  res.end(body);
}

export function readCookie(header: string | undefined, name: string): string | null {
  for (const part of (header ?? "").split(";")) {
    const eq = part.indexOf("=");
    if (eq > 0 && part.slice(0, eq).trim() === name) return part.slice(eq + 1).trim();
  }
  return null;
}

export function sameState(a: string | null, b: string | null): boolean {
  if (!a || !b) return false;
  const left = Buffer.from(a);
  const right = Buffer.from(b);
  return left.length === right.length && timingSafeEqual(left, right);
}

function stateCookie(value: string, maxAge: number): string {
  return `${STATE_COOKIE}=${value}; Path=/; Max-Age=${maxAge}; HttpOnly; Secure; SameSite=Lax`;
}

export class RateLimiter {
  readonly #hits = new Map<string, { start: number; count: number }>();
  readonly #limit: number;
  readonly #windowMs: number;

  constructor(limit: number, windowMs: number) {
    this.#limit = limit;
    this.#windowMs = windowMs;
  }

  allow(key: string, now: number): boolean {
    const hit = this.#hits.get(key);
    if (hit === undefined || now - hit.start >= this.#windowMs) {
      if (this.#hits.size >= 10_000) this.#sweep(now);
      this.#hits.set(key, { start: now, count: 1 });
      return true;
    }
    hit.count += 1;
    return hit.count <= this.#limit;
  }

  get size(): number {
    return this.#hits.size;
  }

  #sweep(now: number): void {
    for (const [key, hit] of this.#hits) if (now - hit.start >= this.#windowMs) this.#hits.delete(key);
  }
}

// Sau reverse proxy tin cậy (AUTH_TRUST_PROXY=1): lấy địa chỉ proxy đó ghi cuối X-Forwarded-For; không thì địa chỉ
// socket. Không đọc phần đầu của header (khách tự đặt được).
export function clientKey(req: IncomingMessage, trustProxy: boolean): string {
  const forwarded = req.headers["x-forwarded-for"];
  if (trustProxy && typeof forwarded === "string") {
    const last = forwarded.split(",").at(-1)?.trim();
    if (last) return last;
  }
  return req.socket.remoteAddress ?? "unknown";
}

async function exchange(config: AuthConfig, deps: AuthDeps, code: string): Promise<string | null> {
  const res = await deps.fetch(config.tokenUrl, {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({ client_id: config.clientId, client_secret: config.clientSecret, code }),
  });
  if (!res.ok) return null;
  const body = (await res.json()) as { access_token?: unknown };
  return typeof body.access_token === "string" && body.access_token !== "" ? body.access_token : null;
}

interface GitHubUser {
  login?: unknown;
  two_factor_authentication?: unknown;
}

async function fetchUser(config: AuthConfig, deps: AuthDeps, token: string): Promise<GitHubUser | null> {
  const res = await deps.fetch(config.userUrl, {
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "User-Agent": "site-cms-auth",
      "X-GitHub-Api-Version": "2022-11-28",
    },
  });
  return res.ok ? ((await res.json()) as GitHubUser) : null;
}

function start(config: AuthConfig, deps: AuthDeps, res: ServerResponse): void {
  const state = deps.newState();
  const url = new URL(config.authorizeUrl);
  url.searchParams.set("client_id", config.clientId);
  // read:user để GET /user trả trường two_factor_authentication (tài liệu REST GitHub, đọc 2026-12-02).
  url.searchParams.set("scope", "repo read:user");
  url.searchParams.set("state", state);
  res.statusCode = 302;
  res.setHeader("Set-Cookie", stateCookie(state, STATE_TTL_SECONDS));
  res.setHeader("Location", url.href);
  res.end();
}

async function callback(
  config: AuthConfig,
  deps: AuthDeps,
  req: IncomingMessage,
  res: ServerResponse,
  query: URLSearchParams,
): Promise<void> {
  res.setHeader("Set-Cookie", stateCookie("", 0)); // state dùng một lần, kể cả khi thất bại
  const code = query.get("code");
  if (!sameState(readCookie(req.headers.cookie, STATE_COOKIE), query.get("state")) || !code) {
    plain(res, 403, "state không hợp lệ (CSRF)");
    return;
  }
  const token = await exchange(config, deps, code);
  if (token === null) {
    failure(res, 502, config.siteOrigin, "không đổi được mã xác thực");
    return;
  }
  const user = await fetchUser(config, deps, token);
  const login = typeof user?.login === "string" ? user.login.toLowerCase() : "";
  if (!config.admins.has(login)) {
    failure(res, 403, config.siteOrigin, "tài khoản không có quyền quản trị");
    return;
  }
  if (user?.two_factor_authentication !== true) {
    failure(res, 403, config.siteOrigin, "tài khoản phải bật xác thực hai yếu tố");
    return;
  }
  popup(
    res,
    200,
    config.siteOrigin,
    `authorization:${PROVIDER}:success:${JSON.stringify({ token, provider: PROVIDER })}`,
  );
}

export function createHandler(
  config: AuthConfig,
  deps: AuthDeps = DEFAULT_DEPS,
): (req: IncomingMessage, res: ServerResponse) => Promise<void> {
  const limiter = new RateLimiter(config.rateLimit, config.windowMs);
  return async (req, res) => {
    baseHeaders(res);
    const url = new URL(req.url ?? "/", "http://proxy.invalid");
    if (url.pathname !== "/auth" && url.pathname !== "/callback") return plain(res, 404, "không có");
    if (req.method !== "GET") {
      res.setHeader("Allow", "GET");
      return plain(res, 405, "chỉ GET");
    }
    if (!limiter.allow(clientKey(req, config.trustProxy), deps.now())) {
      res.setHeader("Retry-After", String(Math.ceil(config.windowMs / 1000)));
      return plain(res, 429, "quá nhiều lần thử, đợi rồi thử lại");
    }
    if (url.pathname === "/auth") return start(config, deps, res);
    try {
      await callback(config, deps, req, res, url.searchParams);
    } catch {
      failure(res, 502, config.siteOrigin, "lỗi khi gọi git host");
    }
  };
}
