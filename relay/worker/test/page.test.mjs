import { createServer } from "node:http";
import { createPublicKey, verify } from "node:crypto";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { freemem } from "node:os";
import { chromium } from "playwright";
import ece from "http_ece";
import { expect, test } from "vitest";
import { phone, post, signed, startRelay } from "./local.mjs";

test("the phone joins, rings on a local push, and stops after answering", async () => {
  // The browser needs 8 GB free. Linux reports usable memory in /proc/meminfo; other systems use os.freemem().
  const availableKiB = process.platform === "linux"
    ? Number((await readFile("/proc/meminfo", "utf8")).match(/^MemAvailable:\s+(\d+)/m)?.[1])
    : freemem() / 1024;
  expect(availableKiB).toBeGreaterThanOrEqual(8 * 1024 * 1024);

  const deliveries = [];
  const receiver = createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    deliveries.push({ path: request.url, headers: request.headers, body: Buffer.concat(chunks) });
    response.writeHead(201).end();
  });
  receiver.listen(0, "127.0.0.1");
  await once(receiver, "listening");

  let relay, browser;
  try {
    const pushOrigin = `http://127.0.0.1:${receiver.address().port}`;
    const handset = phone(pushOrigin + "/phone");
    const second = phone(pushOrigin + "/second");
    relay = await startRelay({ pushOrigin });
    browser = await chromium.launch({ channel: "chromium", headless: true, args: ["--mute-audio"] });
    const context = await browser.newContext({ viewport: { width: 360, height: 640 } });
    await context.grantPermissions(["notifications"], { origin: relay.origin });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    await page.addInitScript(({ subscription, publicKey }) => {
      Object.defineProperty(PushManager.prototype, "subscribe", { value: async (options) => {
        const expected = Array.from(atob(publicKey.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
        if (!options.userVisibleOnly || String(Array.from(options.applicationServerKey)) !== String(expected)) {
          throw new Error("Wrong push subscription options");
        }
        return { toJSON: () => subscription, unsubscribe: async () => true };
      } });
      window.audioStarts = 0;
      window.audioStops = 0;
      const start = OscillatorNode.prototype.start;
      OscillatorNode.prototype.start = function (...args) {
        window.audioStarts++;
        return start.apply(this, args);
      };
      const disconnect = GainNode.prototype.disconnect;
      GainNode.prototype.disconnect = function (...args) {
        window.audioStops++;
        return disconnect.apply(this, args);
      };
    }, { subscription: handset.subscription, publicKey: relay.publicKey });

    const cdp = await context.newCDPSession(page);
    const registrations = new Map();
    const errors = [];
    cdp.on("ServiceWorker.workerErrorReported", ({ errorMessage }) => errors.push(errorMessage.errorMessage));
    page.on("pageerror", (error) => errors.push(error.message));
    cdp.on("ServiceWorker.workerRegistrationUpdated", ({ registrations: updates }) => {
      for (const entry of updates) registrations.set(entry.scopeURL, entry.registrationId);
    });
    await cdp.send("ServiceWorker.enable");
    const open = await page.goto(relay.origin);
    expect(open.status()).toBe(200);
    expect(await page.evaluate(() => Notification.permission)).toBe("granted");
    const join = await signed(relay, "/v1/join", { data: {} });
    const { code } = await join.json();
    await page.getByLabel("Your name").fill("Jules");
    await page.getByLabel("Join code").fill(code);
    await page.getByRole("button", { name: "Join this home" }).click();
    await expect.poll(() => page.getByText("Ready for alerts", { exact: true }).isVisible()).toBe(true);
    await expect.poll(() => registrations.has(relay.origin + "/")).toBe(true);

    const secondJoin = await signed(relay, "/v1/join", { data: {} });
    const secondCode = (await secondJoin.json()).code;
    const secondSub = await post(relay, "/v1/subscribe",
      { code: secondCode, name: "Pat", subscription: second.subscription });
    expect(secondSub.status).toBe(201);
    const data = { id: "page-alert" };
    const alert = await signed(relay, "/v1/alert", { data });
    expect(alert.status).toBe(201);
    expect(await alert.json()).toMatchObject({ pushed: 2, pushFailed: 0 });
    expect(deliveries.map(({ path }) => path).sort()).toEqual(["/phone", "/second"]);
    const { headers, body } = deliveries.find(({ path }) => path === "/phone");
    expect(headers["content-encoding"]).toBe("aes128gcm");
    const [, jwt, rawKey] = /^vapid t=([^,]+),\s*k=(.+)$/i.exec(headers.authorization);
    expect(rawKey).toBe(relay.publicKey);
    const [protectedHeader, claims, signature] = jwt.split(".");
    const key = Buffer.from(rawKey, "base64url");
    const verifier = createPublicKey({ format: "jwk", key: { kty: "EC", crv: "P-256",
      x: key.subarray(1, 33).toString("base64url"), y: key.subarray(33).toString("base64url") } });
    expect(verify("sha256", Buffer.from(`${protectedHeader}.${claims}`),
      { key: verifier, dsaEncoding: "ieee-p1363" }, Buffer.from(signature, "base64url"))).toBe(true);
    expect(JSON.parse(Buffer.from(claims, "base64url"))).toMatchObject({ aud: pushOrigin });
    const message = ece.decrypt(body, { version: "aes128gcm",
      privateKey: handset.privateKey, authSecret: handset.authSecret }).toString();
    expect(JSON.parse(message)).toMatchObject({ kind: "alert", id: data.id });

    await cdp.send("ServiceWorker.deliverPushMessage", { origin: relay.origin,
      registrationId: registrations.get(relay.origin + "/"), data: message });
    const heading = page.getByRole("heading", { name: "Mum may need help" });
    const button = page.getByRole("button", { name: "I am on it" });
    try {
      await expect.poll(() => heading.isVisible(), { timeout: 5000 }).toBe(true);
      await expect.poll(() => page.evaluate(async () =>
        (await (await navigator.serviceWorker.ready).getNotifications()).map((n) => n.title)
      ), { timeout: 5000 }).toContain("Mum may need help");
    } catch (error) {
      const state = await page.evaluate(async () => ({
        cache: await caches.keys(),
        entries: (await (await caches.open("stillwatch-alerts-v1")).keys()).map((entry) => entry.url),
        notifications: (await (await navigator.serviceWorker.ready).getNotifications()).map((n) => n.title),
        notice: document.querySelector("#notice").textContent,
      }));
      throw new Error(`Push was not shown. ${JSON.stringify({ errors, state })}`, { cause: error });
    }
    await expect.poll(() => page.evaluate(() => window.audioStarts), { timeout: 5000 }).toBeGreaterThan(3);
    for (const viewport of [{ width: 360, height: 640 }, { width: 430, height: 932 }]) {
      await page.setViewportSize(viewport);
      const box = await button.boundingBox();
      expect(box.height).toBeGreaterThanOrEqual(48);
      expect(box.y + box.height).toBeLessThanOrEqual(viewport.height);
      expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(viewport.width);
    }
    let sendAnswer;
    const holdAnswer = new Promise((resolve) => { sendAnswer = resolve; });
    await page.route(relay.origin + "/v1/ack", async (route) => {
      await holdAnswer;
      await route.continue();
    });
    try {
      await button.click();
      await expect.poll(() => page.evaluate(() => window.audioStops)).toBe(1);
    } finally {
      sendAnswer();
    }
    await expect.poll(() => page.getByText("You answered", { exact: true }).isVisible()).toBe(true);
    expect(deliveries).toHaveLength(3);
    expect(deliveries[2].path).toBe("/second");
    const resolved = ece.decrypt(deliveries[2].body, { version: "aes128gcm",
      privateKey: second.privateKey, authSecret: second.authSecret }).toString();
    expect(JSON.parse(resolved)).toMatchObject({ kind: "resolved", id: data.id, answeredBy: "Jules" });
    const status = await signed(relay, "/v1/status/page-alert", { method: "GET" });
    expect(await status.json()).toMatchObject({ id: data.id, answeredBy: "Jules" });
    await page.reload();
    await expect.poll(() => page.getByText("Ready for alerts", { exact: true }).isVisible()).toBe(true);
    expect(await heading.isVisible()).toBe(false);
    console.log("Local push decrypted, shown, rung, and answered at both phone sizes.");
  } finally {
    receiver.close();
    try { await browser?.close(); } finally { await relay?.stop(); }
  }
});
