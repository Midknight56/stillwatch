/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
"use strict";

const element = (id) => document.getElementById(id);
const svg = (tag) => document.createElementNS("http://www.w3.org/2000/svg", tag);
const form = element("setup-form");
const fields = form.elements;
const diagram = element("room-diagram");
const zone = element("zone");
const message = element("zone-result");
const saveResult = element("setup-result");
const names = {FLOOR: "Floor", BED: "Bed", SOFA: "Sofa", CHAIR: "Chair"};
let zones = {};
let draft = [];

function pointsString(points) {
    return points.map(([x, y]) => `${x * 1000},${y * 650}`).join(" ");
}

function draw() {
    const shapes = document.createDocumentFragment();
    const list = document.createDocumentFragment();
    for (const [name, polygons] of Object.entries(zones)) {
        polygons.forEach((points, index) => {
            const polygon = svg("polygon");
            polygon.dataset.zone = name;
            polygon.setAttribute("points", pointsString(points));
            shapes.append(polygon);

            const item = document.createElement("li");
            const label = `${names[name]} ${index + 1}`;
            const text = document.createElement("span");
            text.textContent = label;
            const remove = document.createElement("button");
            remove.type = "button";
            remove.textContent = "Remove";
            remove.setAttribute("aria-label", `Remove ${label}`);
            remove.addEventListener("click", () => {
                polygons.splice(index, 1);
                if (!polygons.length) delete zones[name];
                message.textContent = `${label} removed.`;
                draw();
                zone.focus();
            });
            item.append(text, remove);
            list.append(item);
        });
    }
    element("saved-zones").replaceChildren(shapes);
    element("zones-list").replaceChildren(list);
    drawDraft();
}

function drawDraft() {
    const content = document.createDocumentFragment();
    const line = svg("polyline");
    line.setAttribute("points", pointsString(draft));
    content.append(line);
    for (const [x, y] of draft) {
        const point = svg("circle");
        point.setAttribute("cx", x * 1000);
        point.setAttribute("cy", y * 650);
        point.setAttribute("r", 10);
        content.append(point);
    }
    element("draft-zone").replaceChildren(content);
    element("undo-point").disabled = !draft.length;
    element("add-zone").disabled = draft.length < 3;
}

function addPoint(x, y) {
    if (draft.length === 24) {
        message.textContent = "Add this zone or undo a corner before drawing more.";
        return;
    }
    const point = [Number(x.toFixed(4)), Number(y.toFixed(4))];
    if (draft.some(([px, py]) => px === point[0] && py === point[1])) {
        message.textContent = "Choose a different corner.";
        return;
    }
    draft.push(point);
    message.textContent = `${draft.length} corners selected.`;
    drawDraft();
}

diagram.addEventListener("click", (event) => {
    if (element("setup-fields").disabled) return;
    const screen = new DOMPoint(event.clientX, event.clientY);
    const point = screen.matrixTransform(diagram.getScreenCTM().inverse());
    const x = point.x / 1000;
    const y = point.y / 650;
    if (x >= 0 && x <= 1 && y >= 0 && y <= 1) addPoint(x, y);
});
element("add-point").addEventListener("click", () => {
    const x = element("corner-x");
    const y = element("corner-y");
    if (!x.value || !y.value || !x.validity.valid || !y.validity.valid) {
        message.textContent = "Enter two numbers from 0 to 100.";
        return;
    }
    addPoint(x.valueAsNumber / 100, y.valueAsNumber / 100);
    x.focus();
});
element("undo-point").addEventListener("click", () => {
    draft.pop();
    message.textContent = `${draft.length} corners selected.`;
    drawDraft();
});
element("add-zone").addEventListener("click", () => {
    const polygons = zones[zone.value] || [];
    if (polygons.length === 8) {
        message.textContent = "Remove an existing area before adding another of this type.";
        return;
    }
    polygons.push(draft);
    zones[zone.value] = polygons;
    draft = [];
    message.textContent = `${names[zone.value]} area added. Save setup to keep it.`;
    draw();
});

async function loadSetup() {
    try {
        const response = await fetch("/api/setup", {signal: AbortSignal.timeout(3000)});
        if (!response.ok) throw new Error();
        const data = await response.json();
        zones = data.zones;
        for (const key of ["family", "emergency", "email"]) fields[key].value = data.contacts[key];
        fields.quietStart.value = data.quiet_hours.start;
        fields.quietEnd.value = data.quiet_hours.end;
        for (const key of ["pose", "answer", "family"]) fields[`${key}Wait`].value = data.waits[key];
        draw();
        element("setup-fields").disabled = false;
        saveResult.textContent = "";
    } catch {
        saveResult.textContent = "Could not load setup. Reload the page to try again.";
    }
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (draft.length) {
        saveResult.textContent = "Add the zone you are drawing or undo its corners before saving.";
        return;
    }
    const button = element("save");
    button.disabled = true;
    saveResult.textContent = "Saving setup.";
    const data = {
        zones,
        contacts: Object.fromEntries(["family", "emergency", "email"].map((key) => [key, fields[key].value])),
        quiet_hours: {start: fields.quietStart.value, end: fields.quietEnd.value},
        waits: Object.fromEntries(["pose", "answer", "family"].map((key) => [key, fields[`${key}Wait`].valueAsNumber])),
    };
    try {
        const response = await fetch("/api/setup", {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify(data), signal: AbortSignal.timeout(3000),
        });
        const receipt = await response.json();
        saveResult.textContent = response.ok ? "Setup saved." : receipt.error;
    } catch {
        saveResult.textContent = "Could not confirm the save. Try saving again.";
    } finally {
        button.disabled = false;
    }
});
loadSetup();
