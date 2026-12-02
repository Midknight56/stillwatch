import { createHmac, randomBytes, randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";
import { mkdir, readFile, rm, writeFile } from "node:fs/promises";
import webPush from "web-push";

const homePath = "../.state/home.json";
const origin = "http://127.0.0.1:8787";

async function createMissing(file, content) {
  try {
    await writeFile(file, content, { flag: "wx", mode: 0o600 });
  } catch (error) {
    if (error.code !== "EEXIST") throw error;
  }
}

async function readHome() {
  return JSON.parse(await readFile(homePath, "utf8"));
}

async function init() {
  await mkdir("../.state", { recursive: true });
  await createMissing(homePath, JSON.stringify({ id: "local-home", key: randomBytes(32).toString("base64url") }));
  const home = await readHome();
  if (home.id !== "local-home" || !/^[A-Za-z0-9_-]{43}$/.test(home.key)) throw new Error("Invalid local home file");
  const { publicKey, privateKey } = webPush.generateVAPIDKeys();
  await createMissing(".dev.vars", [
    `VAPID_PUBLIC_KEY=${publicKey}`, `VAPID_PRIVATE_KEY=${privateKey}`, "VAPID_SUBJECT=mailto:relay@example.test",
  ].join("\n"));
  const d1 = (...args) => execFileSync(process.execPath, [
    "./node_modules/wrangler/bin/wrangler.js", "d1", ...args, "--local", "--persist-to", "../.state/dev",
  ], { env: { ...process.env, WRANGLER_SEND_METRICS: "false" }, stdio: ["ignore", "pipe", "pipe"] });
  d1("migrations", "apply", "stillwatch");
  const seed = `../.state/seed-${randomUUID()}.sql`;
  try {
    await writeFile(seed, `INSERT INTO homes (id, slot, secret) VALUES ('${home.id}', 0, '${home.key}')
      ON CONFLICT (id) DO UPDATE SET secret = excluded.secret;`, { mode: 0o600 });
    d1("execute", "stillwatch", "--file", seed);
  } finally {
    await rm(seed, { force: true });
  }
  console.log("Local home ready.");
}

async function request(path, data) {
  const home = await readHome();
  const method = data ? "POST" : "GET";
  const body = data ? JSON.stringify(data) : "";
  const time = Math.floor(Date.now() / 1000);
  const mac = createHmac("sha256", Buffer.from(home.key, "base64url"))
    .update(`${method}\n${path}\n${home.id}\n${time}\n`).update(body).digest("hex");
  const response = await fetch(origin + path, { method, body: data ? body : undefined,
    headers: { "Content-Type": "application/json", "X-Home": home.id, "X-Time": String(time), "X-Signature": mac },
  });
  console.log(JSON.stringify(await response.json(), null, 2));
  if (!response.ok) process.exitCode = 1;
}

const [command, id] = process.argv.slice(2);
try {
  if (command === "init") await init();
  else if (command === "join") await request("/v1/join", {});
  else if (command === "alert") await request("/v1/alert", { id: id ?? randomUUID() });
  else if (command === "status" && typeof id === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(id)) {
    await request(`/v1/status/${id}`);
  }
  else throw new Error("Use init, join, alert [id], or status <id>.");
} catch (error) {
  console.error(error.status ? `Local setup exited with status ${error.status}.` : error.message);
  process.exitCode = 1;
}
