import webPush from "web-push";
import { unbase64url } from "./auth.mjs";
import { PHONES_PER_HOME } from "./limits.mjs";

const providerHosts = new Set(["fcm.googleapis.com", "updates.push.services.mozilla.com"]);
const base64url = /^[A-Za-z0-9_-]+$/;

function allowedEndpoint(endpoint, env) {
  if (typeof endpoint !== "string" || endpoint.length > 2048) return false;
  try {
    const url = new URL(endpoint);
    if (url.username || url.password || url.hash) return false;
    if (/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/.test(env.LOCAL_PUSH_ORIGIN) &&
        url.origin === env.LOCAL_PUSH_ORIGIN) return true;
    return url.protocol === "https:" && !url.port &&
      (providerHosts.has(url.hostname) || url.hostname.endsWith(".push.apple.com"));
  } catch {
    return false;
  }
}

export async function validSubscription(sub, env) {
  const key = sub?.keys?.p256dh;
  const auth = sub?.keys?.auth;
  if (!allowedEndpoint(sub?.endpoint, env) || typeof key !== "string" ||
      key.length !== 87 || !base64url.test(key) || typeof auth !== "string" ||
      auth.length !== 22 || !base64url.test(auth)) return false;
  try {
    await crypto.subtle.importKey("raw", unbase64url(key), { name: "ECDH", namedCurve: "P-256" }, false, []);
    return true;
  } catch {
    return false;
  }
}

async function send(env, phone, payload) {
  if (!allowedEndpoint(phone.endpoint, env)) return { pushed: false, gone: false };
  try {
    const details = webPush.generateRequestDetails({
      endpoint: phone.endpoint,
      keys: { p256dh: phone.p256dh, auth: phone.auth },
    }, JSON.stringify(payload), {
      contentEncoding: "aes128gcm",
      TTL: 600,
      urgency: "high",
      vapidDetails: {
        subject: env.VAPID_SUBJECT,
        publicKey: env.VAPID_PUBLIC_KEY,
        privateKey: env.VAPID_PRIVATE_KEY,
      },
    });
    const response = await fetch(details.endpoint, {
      method: details.method, headers: details.headers, body: details.body,
      redirect: "manual", signal: AbortSignal.timeout(5000),
    });
    const gone = response.status === 404 || response.status === 410;
    if (response.body) await response.body.cancel();
    return { pushed: response.ok, gone };
  } catch {
    return { pushed: false, gone: false };
  }
}

export async function fanOut(env, home, payload, except = "") {
  const { results: phones } = await env.DB.prepare(`
    SELECT endpoint, p256dh, auth, token_hash FROM phones
    WHERE home = ? AND token_hash <> ? LIMIT ?
  `).bind(home, except, PHONES_PER_HOME).all();
  const deliveries = await Promise.all(phones.map((phone) => send(env, phone, payload)));
  const stale = phones.filter((_, i) => deliveries[i].gone);
  if (stale.length) {
    await env.DB.batch(stale.map(({ token_hash }) =>
      env.DB.prepare("DELETE FROM phones WHERE token_hash = ?").bind(token_hash)));
  }
  const pushed = deliveries.filter((result) => result.pushed).length;
  return { pushed, pushFailed: deliveries.length - pushed };
}
