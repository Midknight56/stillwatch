import { pendingAlerts, rememberAnswer } from "./state.js";
import { createRing } from "./ring.js";

const $ = (selector) => document.querySelector(selector);
const form = $("#join");
const joinButton = $("#join-button");
const ackButton = $("#ack");
const notice = $("#notice");
const storageKey = "stillwatch-phone";
const ring = createRing();
let token = localStorage.getItem(storageKey);
let registration;
let applicationServerKey;
let pending = [];
let refreshVersion = 0;

const joinErrors = {
  join_code: "Get a fresh code from the home device.",
  phone_limit: "This home already has four phones.",
  invalid_subscription: "Check your name and try again in a supported browser.",
  daily_cap: "The relay reached its daily limit. Try after midnight UTC.",
};

function updateSound() {
  for (const button of document.querySelectorAll("[data-sound]")) button.hidden = ring.armed;
  ring.setActive(Boolean(token && pending.length && !ackButton.disabled));
}

function armSound() {
  void ring.arm().then(updateSound).catch(() => {
    notice.textContent = "Sound is off. You can still receive notifications.";
  });
}

function render() {
  const wasHidden = $("#warning").hidden;
  $("#setup").hidden = Boolean(token);
  $("#waiting").hidden = !token || pending.length > 0;
  $("#warning").hidden = !token || pending.length === 0;
  $("#alert-details").textContent = pending.length > 1
    ? `${pending.length} alerts are waiting. Tap to answer the first.`
    : "Tap when you can check on her.";
  if (wasHidden && !$("#warning").hidden) $("#alert-title").focus();
  updateSound();
}

async function refresh() {
  const version = ++refreshVersion;
  const alerts = await pendingAlerts();
  if (version !== refreshVersion) return;
  pending = alerts;
  render();
}

function refreshAlerts() {
  void refresh().catch(() => { notice.textContent = "Could not read alerts. Reload to try again."; });
}

async function post(path, data, credential) {
  const headers = { "Content-Type": "application/json" };
  if (credential) headers.Authorization = `Bearer ${credential}`;
  const response = await fetch(path, { method: "POST", headers, body: JSON.stringify(data) });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!registration || !applicationServerKey) return;
  armSound();
  joinButton.disabled = true;
  notice.textContent = "";
  try {
    const fields = new FormData(form);
    const subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey });
    const result = await post("/v1/subscribe", {
      code: fields.get("code").trim(), name: fields.get("name").trim(), subscription: subscription.toJSON(),
    });
    localStorage.setItem(storageKey, result.token);
    token = result.token;
    render();
  } catch (error) {
    notice.textContent = Notification.permission === "denied"
      ? "Allow notifications in your browser settings, then try again."
      : (joinErrors[error.message] ?? "Could not join. On iPhone, open Stillwatch from your Home Screen.");
  } finally {
    joinButton.disabled = false;
  }
});

ackButton.addEventListener("click", async () => {
  const alert = pending[0];
  if (!alert || !token) return;
  ackButton.disabled = true;
  updateSound();
  try {
    const result = await post("/v1/ack", { id: alert.id }, token);
    await rememberAnswer(alert.id);
    await refresh();
    notice.textContent = result.first ? "You answered" : `${result.answeredBy} answered.`;
    if (registration) {
      const notifications = await registration.getNotifications({ tag: `stillwatch-${alert.id}` });
      for (const notification of notifications) notification.close();
    }
  } catch (error) {
    if (error.message === "phone_auth") {
      localStorage.removeItem(storageKey);
      token = null;
      render();
      notice.textContent = "Get a fresh code to join this home again.";
    } else if (error.message === "unknown_alert") {
      await rememberAnswer(alert.id);
      await refresh();
      notice.textContent = "This alert has expired.";
    } else {
      notice.textContent = "Could not send your answer. Tap again to retry.";
    }
  } finally {
    ackButton.disabled = false;
    updateSound();
  }
});

for (const button of document.querySelectorAll("[data-sound]")) button.addEventListener("click", armSound);
window.addEventListener("focus", refreshAlerts);

async function start() {
  render();
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    notice.textContent = "Web notifications are needed. On iPhone, add Stillwatch to your Home Screen and open it there.";
    return;
  }
  navigator.serviceWorker.addEventListener("message", ({ data }) => {
    if (data.kind === "alert") notice.textContent = "";
    if (data.kind === "resolved") notice.textContent = `${data.answeredBy} answered.`;
    refreshAlerts();
  });
  await navigator.serviceWorker.register("/sw.js", { type: "module" });
  registration = await navigator.serviceWorker.ready;
  refreshAlerts();
  const response = await fetch("/v1/config");
  if (!response.ok) throw new Error("Relay unavailable");
  const { publicKey } = await response.json();
  applicationServerKey = Uint8Array.from(atob(publicKey.replaceAll("-", "+").replaceAll("_", "/")),
    (character) => character.charCodeAt(0));
  joinButton.disabled = false;
}

void start().catch(() => { notice.textContent = "Could not reach the relay. Reload to try again."; });
