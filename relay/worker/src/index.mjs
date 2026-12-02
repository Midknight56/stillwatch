import { digest, parseBody, randomToken, readBody, signedHeaders, validId, validSignature } from "./auth.mjs";
import { admitHome, admitRelay, HOME_PER_DAY, PHONES_PER_HOME, SECONDS_PER_DAY } from "./limits.mjs";
import { fanOut, validSubscription } from "./push.mjs";

const joinLifetime = 600;
const json = (value, status = 200, headers = {}) =>
  Response.json(value, { status, headers: { "Cache-Control": "no-store", ...headers } });
const error = (code, status) => json({ error: code }, status);

function throttled(scope, now) {
  return json({ error: "daily_cap", scope }, 429, {
    "Retry-After": String(SECONDS_PER_DAY - now % SECONDS_PER_DAY),
  });
}

const alertFields = "id, created AS createdAt, answered_by AS answeredBy, answered_at AS answeredAt";

function getAlert(db, home, id, day) {
  return db.prepare(`SELECT ${alertFields} FROM alerts WHERE home = ? AND id = ? AND day >= ?`)
    .bind(home, id, day - 1).first();
}

async function createAlert(env, home, id, { now, day, count }) {
  const slot = (day % 2) * HOME_PER_DAY + count - 1;
  const alert = await env.DB.prepare(`
    INSERT INTO alerts (home, slot, id, day, created)
    SELECT ?, ?, ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM alerts WHERE home = ? AND id = ?)
    ON CONFLICT (home, slot) DO UPDATE SET id = excluded.id, day = excluded.day,
      created = excluded.created, answered_by = NULL, answered_at = NULL
    WHERE alerts.day < excluded.day
    RETURNING ${alertFields}
  `).bind(home, slot, id, day, now, home, id).first();
  if (!alert) {
    const existing = await getAlert(env.DB, home, id, day);
    return existing ? json(existing) : error("alert_id_used", 409);
  }
  const delivery = await fanOut(env, home, { kind: "alert", id, createdAt: now });
  return json({ ...alert, ...delivery }, 201);
}

async function issueJoin(db, home, now) {
  const code = randomToken(12);
  const expiresAt = now + joinLifetime;
  await db.prepare(`
    INSERT INTO join_codes (home, digest, expires) VALUES (?, ?, ?)
    ON CONFLICT (home) DO UPDATE SET digest = excluded.digest, expires = excluded.expires
  `).bind(home, await digest(code), expiresAt).run();
  return json({ code, expiresAt }, 201);
}

function joinHome(db, hash, now) {
  return db.prepare("SELECT home FROM join_codes WHERE digest = ? AND expires > ?").bind(hash, now).first();
}

async function subscribe(request, env, { now, day }) {
  const bytes = await readBody(request);
  if (!bytes) return error("body_too_large", 413);
  const data = parseBody(bytes);
  if (typeof data?.code !== "string" || !/^[A-Za-z0-9_-]{16}$/.test(data.code)) {
    return error("join_code", 401);
  }
  const hash = await digest(data.code);
  const join = await joinHome(env.DB, hash, now);
  if (!join) return error("join_code", 401);
  if (!await admitHome(env.DB, join.home, day)) return throttled("home", now);

  const name = typeof data.name === "string" ? data.name.trim() : "";
  const sub = data.subscription;
  if (!name || name.length > 48 || /[\u0000-\u001F\u007F]/.test(name) || !await validSubscription(sub, env)) {
    return error("invalid_subscription", 400);
  }
  const token = randomToken(32);
  const tokenHash = await digest(token);
  const [write] = await env.DB.batch([
    env.DB.prepare(`
      INSERT INTO phones (home, endpoint, p256dh, auth, name, token_hash)
      SELECT home, ?, ?, ?, ?, ? FROM join_codes WHERE digest = ? AND expires > ?
        AND ((SELECT COUNT(*) FROM phones WHERE home = join_codes.home) < ?
          OR EXISTS (SELECT 1 FROM phones WHERE home = join_codes.home AND endpoint = ?))
      ON CONFLICT (home, endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth,
        name = excluded.name, token_hash = excluded.token_hash
      RETURNING home
    `).bind(sub.endpoint, sub.keys.p256dh, sub.keys.auth, name, tokenHash, hash, now,
      PHONES_PER_HOME, sub.endpoint),
    env.DB.prepare(`
      DELETE FROM join_codes WHERE digest = ? AND EXISTS (SELECT 1 FROM phones WHERE token_hash = ?)
    `).bind(hash, tokenHash),
  ]);
  if (write.results.length) return json({ token }, 201);
  if (await joinHome(env.DB, hash, now)) return error("phone_limit", 409);
  return error("join_code", 401);
}

async function acknowledge(request, env, { now, day }) {
  const token = request.headers.get("Authorization")?.match(/^Bearer ([A-Za-z0-9_-]{43})$/)?.[1];
  if (!token) return error("phone_auth", 401);
  const tokenHash = await digest(token);
  const phone = await env.DB.prepare("SELECT home, name FROM phones WHERE token_hash = ?").bind(tokenHash).first();
  if (!phone) return error("phone_auth", 401);
  if (!await admitHome(env.DB, phone.home, day)) return throttled("home", now);

  const bytes = await readBody(request);
  if (!bytes) return error("body_too_large", 413);
  const id = parseBody(bytes)?.id;
  if (!validId(id)) return error("invalid_id", 400);
  const first = await env.DB.prepare(`
    UPDATE alerts SET answered_by = ?, answered_at = ?
    WHERE home = ? AND id = ? AND day >= ? AND answered_at IS NULL
    RETURNING ${alertFields}
  `).bind(phone.name, now, phone.home, id, day - 1).first();
  if (first) {
    const delivery = await fanOut(env, phone.home, {
      kind: "resolved", id, answeredBy: first.answeredBy, answeredAt: first.answeredAt,
    }, tokenHash);
    return json({ ...first, first: true, ...delivery });
  }
  const existing = await getAlert(env.DB, phone.home, id, day);
  return existing ? json({ ...existing, first: false }) : error("unknown_alert", 404);
}

async function fromHome(request, env, path, statusId, { now, day }) {
  const signed = signedHeaders(request, now);
  if (!signed) return error("home_auth", 401);
  const record = await env.DB.prepare("SELECT secret FROM homes WHERE id = ?").bind(signed.home).first();
  if (!record) return error("home_auth", 401);

  const body = await readBody(request);
  if (!body) return error("body_too_large", 413);
  if (!await validSignature({ method: request.method, path, signed, secret: record.secret, body })) {
    return error("home_auth", 401);
  }
  const quota = await admitHome(env.DB, signed.home, day);
  if (!quota) return throttled("home", now);

  if (statusId) {
    const alert = await getAlert(env.DB, signed.home, statusId, day);
    return alert ? json(alert) : error("unknown_alert", 404);
  }
  const data = parseBody(body);
  if (!data) return error("invalid_json", 400);
  if (path === "/v1/join") return issueJoin(env.DB, signed.home, now);
  if (!validId(data.id)) return error("invalid_id", 400);
  return createAlert(env, signed.home, data.id, { now, day, count: quota.count });
}

export default {
  async fetch(request, env) {
    const now = Math.floor(Date.now() / 1000);
    const day = Math.floor(now / SECONDS_PER_DAY);
    try {
      if (!await admitRelay(env.DB, day)) return throttled("relay", now);
      const url = new URL(request.url);
      if (url.search) return error("unknown_route", 404);
      const path = url.pathname;
      if (request.method === "GET") {
        if (path === "/v1/config") {
          return env.VAPID_PUBLIC_KEY ? json({ publicKey: env.VAPID_PUBLIC_KEY }) : error("not_configured", 503);
        }
        const id = path.startsWith("/v1/status/") ? path.slice("/v1/status/".length) : null;
        if (validId(id)) return await fromHome(request, env, path, id, { now, day });
      }
      if (request.method === "POST") {
        if (path === "/v1/alert" || path === "/v1/join") {
          return await fromHome(request, env, path, null, { now, day });
        }
        if (path === "/v1/subscribe") return await subscribe(request, env, { now, day });
        if (path === "/v1/ack") return await acknowledge(request, env, { now, day });
      }
      return error("unknown_route", 404);
    } catch {
      return error("relay_unavailable", 503);
    }
  },
};
