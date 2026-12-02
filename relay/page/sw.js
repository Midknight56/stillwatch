import { alreadyAnswered, rememberAlert, rememberAnswer } from "./state.js";

const tag = (id) => `stillwatch-${id}`;
const validId = (id) => typeof id === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(id);

async function windows() {
  return self.clients.matchAll({ type: "window", includeUncontrolled: true });
}

async function tellPages(message) {
  for (const client of await windows()) client.postMessage(message);
}

self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  event.waitUntil((async () => {
    let data;
    try { data = event.data?.json(); } catch { return; }
    if (!validId(data?.id)) return;
    if (data.kind === "alert" && Number.isSafeInteger(data.createdAt)) {
      if (await alreadyAnswered(data.id)) return;
      await rememberAlert(data);
      await tellPages(data);
      await self.registration.showNotification("Mum may need help", {
        body: "Open Stillwatch to answer.",
        tag: tag(data.id),
        icon: "/icon-192.png",
        requireInteraction: true,
      });
    } else if (data.kind === "resolved" && typeof data.answeredBy === "string") {
      await rememberAnswer(data.id);
      await tellPages(data);
      await self.registration.showNotification("Family answered", {
        body: `${data.answeredBy} is on it.`,
        tag: tag(data.id),
        icon: "/icon-192.png",
        silent: true,
      });
    }
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const page = (await windows()).find((client) => new URL(client.url).pathname === "/");
    if (page) await page.focus();
    else await self.clients.openWindow("/");
  })());
});
