import { afterAll, beforeAll, expect, test } from "vitest";
import { phone, post, signed, startRelay } from "./local.mjs";

let relay;
beforeAll(async () => { relay = await startRelay(); });
afterAll(async () => { await relay?.stop(); });

test("accepts a signed alert and rejects changed bytes", async () => {
  const valid = await signed(relay, "/v1/alert", { data: { id: "signed" } });
  expect(valid.status).toBe(201);
  const changed = await signed(relay, "/v1/alert", {
    data: { id: "signed" }, tamper: '{"id":"tampered"}',
  });
  expect(changed.status).toBe(401);
  expect((await signed(relay, "/v1/alert", { data: { id: "signed" } })).status).toBe(200);
});

test("rejects old and future signatures", async () => {
  const now = Math.floor(Date.now() / 1000);
  for (const time of [now - 301, now + 301]) {
    expect((await signed(relay, "/v1/alert", { time, data: { id: "badtime" } })).status).toBe(401);
  }
});

test("only one of two concurrent joins can use a code", async () => {
  const join = await signed(relay, "/v1/join", { data: {} });
  expect(join.status).toBe(201);
  const { code } = await join.json();
  const { subscription } = phone();
  const replies = await Promise.all(["Jules", "Pat"].map((name) =>
    post(relay, "/v1/subscribe", { code, name, subscription })));
  expect(replies.map((reply) => reply.status).sort()).toEqual([201, 401]);
});

test("only a phone in the alert home can answer, and the first answer stays", async () => {
  async function join(home, name, endpoint) {
    const reply = await signed(relay, "/v1/join", { home, data: {} });
    expect(reply.status).toBe(201);
    const { code } = await reply.json();
    const sub = await post(relay, "/v1/subscribe", { code, name, subscription: phone(endpoint).subscription });
    expect(sub.status).toBe(201);
    return (await sub.json()).token;
  }
  const sam = await join(relay.home, "Sam", "http://127.0.0.1:1/sam");
  const lee = await join(relay.home, "Lee", "http://127.0.0.1:1/lee");
  const other = await join(relay.other, "Other", "http://127.0.0.1:1/other");
  const alert = { id: "answer" };
  expect((await signed(relay, "/v1/alert", { data: alert })).status).toBe(201);
  const status = () => signed(relay, "/v1/status/answer", { method: "GET" });
  expect((await (await status()).json()).answeredBy).toBeNull();
  expect((await post(relay, "/v1/ack", alert)).status).toBe(401);
  expect((await post(relay, "/v1/ack", alert, other)).status).toBe(404);
  expect((await post(relay, "/v1/ack", alert, sam)).status).toBe(200);
  expect((await post(relay, "/v1/ack", alert, lee)).status).toBe(200);
  expect(await (await status()).json()).toMatchObject({ id: "answer", answeredBy: "Sam" });
  expect((await signed(relay, "/v1/status/answer", { method: "GET", home: relay.other })).status).toBe(404);
});

test("the home cap allows request 100 and rejects request 101 with HTTP 429", async () => {
  const fresh = await startRelay();
  try {
    const call = () => signed(fresh, "/v1/status/unknown", { method: "GET" });
    const replies = [];
    for (let i = 0; i < 96; i++) replies.push((await call()).status);
    replies.push(...(await Promise.all(Array.from({ length: 5 }, call))).map((r) => r.status));
    expect(replies.filter((status) => status === 404)).toHaveLength(100);
    expect(replies.filter((status) => status === 429)).toHaveLength(1);
    const refused = await call();
    expect(refused.status).toBe(429);
    expect(refused.headers.get("Retry-After")).toMatch(/^\d+$/);
    const other = await signed(fresh, "/v1/status/unknown", { method: "GET", home: fresh.other });
    expect(other.status).toBe(404);
    console.log("Home cap: request 101 of 100 refused with HTTP 429.");
  } finally {
    await fresh.stop();
  }
});

test("the whole relay cap refuses the next request, even before parsing a body", async () => {
  const fresh = await startRelay();
  try {
    const call = () => fetch(fresh.origin + "/v1/alert", { method: "POST", body: "broken" });
    for (let i = 0; i < 1000; i += 10) {
      const replies = await Promise.all(Array.from({ length: 10 }, call));
      expect(replies.map((r) => r.status)).toEqual(Array(10).fill(401));
    }
    expect((await call()).status).toBe(429);
    expect((await signed(fresh, "/v1/status/unknown", { method: "GET" })).status).toBe(429);
    console.log("Relay cap: request 1001 of 1000 refused with HTTP 429.");
  } finally {
    await fresh.stop();
  }
});
