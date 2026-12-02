import { spawn, execFile } from "node:child_process";
import { createHmac, randomBytes, createECDH } from "node:crypto";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { once } from "node:events";
import { promisify } from "node:util";

const run = promisify(execFile);
const cli = "./node_modules/wrangler/bin/wrangler.js";
const localEnv = { ...process.env, WRANGLER_SEND_METRICS: "false" };
const state = "../.state";

export async function startRelay({ pushOrigin = "http://127.0.0.1:1" } = {}) {
  await mkdir(state, { recursive: true });
  const dir = await mkdtemp(`${state}/test-`);
  const home = { id: "sample", key: randomBytes(32) };
  const other = { id: "other", key: randomBytes(32) };
  const vapid = createECDH("prime256v1");
  vapid.generateKeys();
  const publicKey = vapid.getPublicKey().toString("base64url");
  const vars = `${dir}/.dev.vars`;
  await writeFile(vars, [
    `VAPID_PUBLIC_KEY=${publicKey}`,
    `VAPID_PRIVATE_KEY=${Buffer.from(vapid.getPrivateKey().toString("hex").padStart(64, "0"), "hex").toString("base64url")}`,
    "VAPID_SUBJECT=mailto:relay@example.test",
    `LOCAL_PUSH_ORIGIN=${pushOrigin}`,
  ].join("\n"), { mode: 0o600 });

  const d1 = (...args) => run(process.execPath, [cli, "d1", ...args, "--local",
    "--persist-to", dir], { env: localEnv });

  let child;
  async function stop() {
    if (child && child.exitCode === null && child.signalCode === null) {
      const exit = once(child, "exit");
      child.kill("SIGTERM");
      await exit;
    }
    // Windows may hold the local database file for a moment after the Worker exits.
    await rm(dir, { recursive: true, force: true, maxRetries: 20, retryDelay: 250 });
  }

  try {
    await d1("migrations", "apply", "stillwatch");
    const seed = `${dir}/seed.sql`;
    await writeFile(seed, [home, other].map(({ id, key }, slot) =>
      `INSERT INTO homes (id, slot, secret) VALUES ('${id}', ${slot}, '${key.toString("base64url")}');`
    ).join("\n"), { mode: 0o600 });
    await d1("execute", "stillwatch", "--file", seed);
    child = spawn(process.execPath, [cli, "dev", "--local", "--ip", "127.0.0.1",
      "--port", "0", "--inspector-port", "0", "--persist-to", dir, "--env-file", vars],
    { env: localEnv, stdio: ["ignore", "pipe", "pipe"] });
    const origin = await new Promise((resolve, reject) => {
      let output = "";
      const timeout = setTimeout(() => reject(new Error(`Local relay startup timed out\n${output}`)), 20000);
      child.on("exit", (code) => {
        clearTimeout(timeout);
        reject(new Error(`Local relay exited with ${code}\n${output}`));
      });
      child.on("error", reject);
      function collect(data) {
        output = (output + data).slice(-12000);
        const url = output.match(/Ready on (http:\/\/127\.0\.0\.1:\d+)/)?.[1];
        if (url) {
          clearTimeout(timeout);
          resolve(url);
        }
      }
      child.stdout.on("data", collect);
      child.stderr.on("data", collect);
    });
    return { origin, home, other, publicKey, stop };
  } catch (error) {
    await stop();
    throw error;
  }
}

export function signed(relay, path, { method = "POST", data, home = relay.home,
  time = Math.floor(Date.now() / 1000), tamper } = {}) {
  const body = data === undefined ? "" : JSON.stringify(data);
  const mac = createHmac("sha256", home.key)
    .update(`${method}\n${path}\n${home.id}\n${time}\n`).update(body).digest("hex");
  return fetch(relay.origin + path, { method, body: method === "GET" ? undefined : (tamper ?? body),
    headers: { "Content-Type": "application/json", "X-Home": home.id,
      "X-Time": String(time), "X-Signature": mac } });
}

export function post(relay, path, data, token) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(relay.origin + path, { method: "POST", headers, body: JSON.stringify(data) });
}

export function phone(endpoint = "http://127.0.0.1:1/push") {
  const privateKey = createECDH("prime256v1");
  privateKey.generateKeys();
  const authSecret = randomBytes(16);
  return { privateKey, authSecret, subscription: { endpoint, keys: {
    p256dh: privateKey.getPublicKey().toString("base64url"), auth: authSecret.toString("base64url"),
  } } };
}
