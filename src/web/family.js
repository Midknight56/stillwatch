/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
"use strict";

const element = (id) => document.getElementById(id);
const svg = (tag) => document.createElementNS("http://www.w3.org/2000/svg", tag);
const bones = [[0, 7], [0, 8], [7, 11], [8, 12], [11, 12], [11, 13], [13, 15],
    [12, 14], [14, 16], [11, 23], [12, 24], [23, 24], [23, 25], [25, 27],
    [24, 26], [26, 28], [27, 31], [28, 32]];
const bodyJoints = [0, 7, 8, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28, 31, 32];
const healthStyles = {"Pose current": "good", "Pose unclear": "caution", "Last pose is old": "caution"};
const day = element("day");
const button = element("ok");
let current;
let connected = false;
let sending = false;
let chosenDay = false;
let pollTimer;
let reading = false;
const rendered = new Map();

function updateText(node, value) {
    if (node.textContent !== value) node.textContent = value;
}

function changed(key, data) {
    const value = JSON.stringify(data);
    if (rendered.get(key) === value) return false;
    rendered.set(key, value);
    return true;
}

function drawPose(points, health) {
    element("pose").dataset.old = health !== "Pose current";
    // A report without joints has nothing to draw, so hide the empty figure.
    element("pose").closest("figure").hidden = !points.some(Boolean);
    if (!changed("pose", points)) return;
    const content = document.createDocumentFragment();
    for (const [a, b] of bones) {
        if (!points[a] || !points[b]) continue;
        const line = svg("line");
        line.dataset.link = `${a}-${b}`;
        line.setAttribute("x1", points[a][0]);
        line.setAttribute("y1", points[a][1]);
        line.setAttribute("x2", points[b][0]);
        line.setAttribute("y2", points[b][1]);
        content.append(line);
    }
    for (const i of bodyJoints) {
        if (!points[i]) continue;
        const dot = svg("circle");
        dot.setAttribute("cx", points[i][0]);
        dot.setAttribute("cy", points[i][1]);
        dot.setAttribute("r", i === 0 ? "25" : "12");
        content.append(dot);
    }
    element("pose-points").replaceChildren(content);
}

function entry(list, title, detail, time) {
    const item = document.createElement("li");
    const strong = document.createElement("strong");
    strong.textContent = title;
    item.append(strong);
    if (detail) {
        const text = document.createElement("span");
        text.textContent = detail;
        item.append(text);
    }
    if (time) {
        const stamp = document.createElement("time");
        stamp.dateTime = time;
        // Keep the wall clock shown on the home calendar day.
        stamp.textContent = `${time.slice(0, 10)} · ${time.slice(11, 16)}`;
        item.append(stamp);
    }
    list.append(item);
}

function renderTimeline(rows) {
    if (!changed("timeline", rows)) return;
    const list = document.createDocumentFragment();
    for (const row of rows) {
        const label = row.posture ? `${row.state} · ${row.posture}` : row.state;
        entry(list, label, row.incident === "0" ? "" : `Incident ${row.incident}`, row.time);
        list.lastChild.dataset.tone = row.state.endsWith("alert") ? "alert" : row.state === "Checking" ? "check" : "";
    }
    if (!rows.length) entry(list, "No observations for this day.");
    element("timeline").replaceChildren(list);
}

function renderAlerts(rows) {
    if (!changed("alerts", rows)) return;
    const list = document.createDocumentFragment();
    for (const row of rows) {
        const detail = row.time ? `Incident ${row.incident}` : `Incident ${row.incident} · Date unavailable`;
        entry(list, row.level, detail, row.time);
    }
    if (!rows.length) entry(list, "No alerts recorded.");
    element("alerts").replaceChildren(list);
}

function updateButton() {
    button.hidden = current?.state !== "Checking" || current.incident === "0";
    button.disabled = !connected || current?.health === "Guard unavailable" || sending;
}

function render(state) {
    current = state;
    const health = state.incident !== "0" && state.health === "Last pose is old"
        ? "Camera paused" : state.health;
    updateText(element("health"), health);
    element("health").dataset.health = healthStyles[health] || "waiting";
    updateText(element("phase"), state.state);
    element("phase").dataset.active = state.incident !== "0";
    // The status card takes its colour from the guard state: calm, checking or alert.
    element("live").dataset.tone = state.state.endsWith("alert") ? "alert"
        : state.state === "Checking" ? "check" : state.state === "Normal" ? "well" : "waiting";
    element("incident").hidden = state.incident === "0";
    updateText(element("incident"), `Incident ${state.incident}`);
    updateText(element("posture"), state.pose?.posture || "No pose yet");
    element("object-details").hidden = !state.pose?.object;
    updateText(element("object"), state.pose?.object || "");
    element("fall").hidden = !state.pose?.fall;
    if (!chosenDay) day.value = state.day;
    const feedback = element("answer-result");
    if (feedback.dataset.incident && state.incident !== "0" && feedback.dataset.incident !== state.incident) {
        // A new check has started, so the message belongs to an earlier one.
        feedback.textContent = "";
        delete feedback.dataset.incident;
    }
    drawPose(state.pose?.points || [], state.health);
    renderTimeline(state.timeline);
    renderAlerts(state.alerts);
    updateButton();
}

async function poll() {
    if (reading) return;
    clearTimeout(pollTimer);
    reading = true;
    const selected = chosenDay ? day.value : "";
    try {
        const query = selected ? `?day=${encodeURIComponent(selected)}` : "";
        const response = await fetch(`/api/state${query}`, {signal: AbortSignal.timeout(3000)});
        if (!response.ok) throw new Error();
        const state = await response.json();
        connected = true;
        element("connection").hidden = true;
        if (selected === (chosenDay ? day.value : "")) render(state);
    } catch {
        connected = false;
        updateButton();
        updateText(element("connection"), current ? "Connection lost. Showing the last update." :
            "Stillwatch is unreachable. Trying again.");
        element("connection").hidden = false;
    } finally {
        reading = false;
        pollTimer = setTimeout(poll, 400);
    }
}

async function answer() {
    if (button.hidden || button.disabled) return;
    const incident = current.incident;
    const feedback = element("answer-result");
    sending = true;
    updateButton();
    feedback.textContent = "Sending your OK.";
    feedback.dataset.incident = incident;
    try {
        const response = await fetch("/api/answer", {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({incident, reply: "FINE"}), signal: AbortSignal.timeout(3000),
        });
        if (response.ok) {
            feedback.textContent = "Your OK was received.";
        } else {
            const data = await response.json();
            feedback.textContent = data.error;
        }
    } catch {
        feedback.textContent = "Could not confirm your OK. Check the current status before trying again.";
    } finally {
        sending = false;
        await poll();
        updateButton();
    }
}

day.addEventListener("change", () => {
    chosenDay = Boolean(day.value);
    poll();
});
button.addEventListener("click", answer);
poll();
