const encoder = new TextEncoder();
const timestampWindow = 300;
const maxBody = 8192;
export const validId = (value) => typeof value === "string" && /^[a-zA-Z0-9_-]{1,64}$/.test(value);

export function base64url(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

export function unbase64url(value) {
  return Uint8Array.from(atob(value.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
}

export function randomToken(size) {
  return base64url(crypto.getRandomValues(new Uint8Array(size)));
}

export async function digest(value) {
  return base64url(new Uint8Array(await crypto.subtle.digest("SHA-256", encoder.encode(value))));
}

export async function readBody(request) {
  if (!request.body) return new Uint8Array();
  if (Number(request.headers.get("Content-Length")) > maxBody) return null;
  const result = new Uint8Array(maxBody);
  const reader = request.body.getReader();
  let length = 0;
  while (true) {
    const { value, done } = await reader.read();
    if (done) return result.subarray(0, length);
    if (length + value.length > maxBody) {
      await reader.cancel();
      return null;
    }
    result.set(value, length);
    length += value.length;
  }
}

export function parseBody(bytes) {
  try {
    const value = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
    if (value && !Array.isArray(value) && typeof value === "object") return value;
  } catch {
    return null;
  }
  return null;
}

export function signedHeaders(request, now) {
  const home = request.headers.get("X-Home");
  const time = request.headers.get("X-Time");
  const mac = request.headers.get("X-Signature");
  if (!validId(home) || !/^\d{10}$/.test(time) || Math.abs(now - Number(time)) > timestampWindow ||
      !/^[a-f0-9]{64}$/.test(mac)) return null;
  return { home, time, mac };
}

export async function validSignature({ method, path, signed, secret, body }) {
  const prefix = encoder.encode(`${method}\n${path}\n${signed.home}\n${signed.time}\n`);
  const message = new Uint8Array(prefix.length + body.length);
  message.set(prefix);
  message.set(body, prefix.length);
  const key = await crypto.subtle.importKey("raw", unbase64url(secret), { name: "HMAC", hash: "SHA-256" },
    false, ["verify"]);
  const mac = Uint8Array.from(signed.mac.match(/../g), (pair) => parseInt(pair, 16));
  return crypto.subtle.verify("HMAC", key, mac, message);
}
