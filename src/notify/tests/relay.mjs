// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Adrian Ferguson
import assert from "node:assert/strict";
import { once } from "node:events";
import { writeFile, stat } from "node:fs/promises";
import { createServer } from "node:http";
import { freemem } from "node:os";
import { join } from "node:path";
import { setTimeout as pause } from "node:timers/promises";
import ece from "http_ece";
import { chromium } from "playwright";
import { phone, signed, startRelay } from "./local.mjs";

const [work] = process.argv.slice(2);

async function exists(file) {
  return stat(join(work, file)).then(() => true, (error) => {
    if (error.code === "ENOENT") return false;
    throw error;
  });
}

async function waitFor(condition, deadline, message) {
  while (Date.now() < deadline) {
    if (await exists("stop")) throw new Error("T5 stopped");
    const value = await condition();
    if (value) return value;
    await pause(100);
  }
  throw new Error(message);
}

const deliveries = [];
const receiver = createServer(async (req, res) => {
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  if (req.method !== "POST" || req.url !== "/family") return res.writeHead(404).end();
  deliveries.push(Buffer.concat(chunks));
  res.writeHead(201).end();
});
receiver.listen(0, "127.0.0.1");
await once(receiver, "listening");

let relay, browser, gateway;
try {
  const pushOrigin = `http://127.0.0.1:${receiver.address().port}`;
  const family = phone(pushOrigin + "/family");
  relay = await startRelay({ pushOrigin });
  assert.ok(freemem() >= 8 * 1024 ** 3, "T5 needs 8 GiB free for the hidden browser");
  browser = await chromium.launch({ channel: "chromium", headless: true, args: ["--mute-audio"] });
  const context = await browser.newContext({ viewport: { width: 360, height: 640 } });
  await context.grantPermissions(["notifications"], { origin: relay.origin });
  const page = await context.newPage();
  await page.addInitScript((subscription) => {
    Object.defineProperty(PushManager.prototype, "subscribe", {
      value: async () => ({ toJSON: () => subscription, unsubscribe: async () => true }),
    });
  }, family.subscription);
  const protocol = await context.newCDPSession(page);
  let registrationId;
  protocol.on("ServiceWorker.workerRegistrationUpdated", ({ registrations }) => {
    for (const registration of registrations) {
      if (registration.scopeURL === relay.origin + "/") registrationId = registration.registrationId;
    }
  });
  await protocol.send("ServiceWorker.enable");
  assert.equal((await page.goto(relay.origin)).status(), 200);
  const response = await signed(relay, "/v1/join", { data: {} });
  assert.equal(response.status, 201);
  const { code } = await response.json();
  await page.getByLabel("Your name").fill("Family Test");
  await page.getByLabel("Join code").fill(code);
  await page.getByRole("button", { name: "Join this home" }).click();
  await page.getByText("Ready for alerts", { exact: true }).waitFor({ timeout: 8000 });
  await waitFor(() => registrationId, Date.now() + 8000, "Family page did not register");
  console.log("PASS family phone page joined the local relay");

  gateway = createServer(async (req, res) => {
    const match = /^\/v1\/(config|alert|status\/[\w-]{1,64})$/.test(req.url);
    if (!match) return res.writeHead(404).end();
    try {
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      const headers = new Headers();
      for (const field of ["content-type", "x-home", "x-time", "x-signature"]) {
        if (req.headers[field]) headers.set(field, req.headers[field]);
      }
      const result = await fetch(relay.origin + req.url, {
        method: req.method, headers, redirect: "error",
        body: req.method === "POST" ? Buffer.concat(chunks) : undefined,
      });
      const body = Buffer.from(await result.arrayBuffer());
      res.writeHead(result.status, {
        "Content-Type": result.headers.get("Content-Type") ?? "application/json",
        "Content-Length": body.length,
        "Connection": "close",
      }).end(body);
    } catch {
      res.writeHead(502).end();
    }
  });
  gateway.listen(0, "127.0.0.1");
  await once(gateway, "listening");
  await writeFile(join(work, ".dev.vars"), [
    `SW_RELAY_HOME=${relay.home.id}`,
    `SW_RELAY_SECRET=${relay.home.key.toString("base64url")}`,
    "",
  ].join("\n"), { mode: 0o600 });
  await writeFile(join(work, "gateway-port"), String(gateway.address().port));

  await waitFor(() => exists("guest-ready"), Date.now() + 240000, "Guest did not publish a family record");
  const delivery = await waitFor(() => deliveries[0], Date.now() + 8000,
    "Family alert from guest did not reach local relay and phone page");
  const data = ece.decrypt(delivery, {
    version: "aes128gcm", privateKey: family.privateKey, authSecret: family.authSecret,
  }).toString();
  const message = JSON.parse(data);
  assert.equal(message.kind, "alert");
  assert.match(message.id, /^[\w-]{1,64}$/);
  await protocol.send("ServiceWorker.deliverPushMessage", { origin: relay.origin, registrationId, data });
  await page.getByRole("heading", { name: "Mum may need help" }).waitFor({ timeout: 8000 });
  console.log("PASS guest family alert reached the relay and phone page");
} catch (error) {
  console.error(`FAIL ${error.message}`);
  process.exitCode = 1;
} finally {
  gateway?.close();
  receiver.close();
  try {
    await browser?.close();
  } finally {
    await relay?.stop();
  }
}
