const cacheName = "stillwatch-alerts-v1";
const maxAge = 48 * 60 * 60;
const entry = (kind, id) => `/${kind}/${id}`;
const seconds = () => Math.floor(Date.now() / 1000);
const expired = (item) => item.at + maxAge < seconds();

export async function rememberAlert({ id, createdAt }) {
  const cache = await caches.open(cacheName);
  await cache.put(entry("pending", id), Response.json({ id, at: createdAt }));
}

export async function rememberAnswer(id) {
  const cache = await caches.open(cacheName);
  await cache.put(entry("answered", id), Response.json({ id, at: seconds() }));
  await cache.delete(entry("pending", id));
}

export async function alreadyAnswered(id) {
  const cache = await caches.open(cacheName);
  const marker = await cache.match(entry("answered", id));
  return Boolean(marker && !expired(await marker.json()));
}

export async function pendingAlerts() {
  const cache = await caches.open(cacheName);
  const pending = [];
  const answered = new Set();
  for (const request of await cache.keys()) {
    const path = new URL(request.url).pathname;
    const response = await cache.match(request);
    if (!response) continue;
    const item = await response.json();
    if (expired(item)) await cache.delete(request);
    else if (path.startsWith("/answered/")) answered.add(item.id);
    else pending.push(item);
  }
  return pending.filter((item) => !answered.has(item.id)).sort((a, b) => a.at - b.at);
}
