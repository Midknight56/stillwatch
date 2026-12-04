# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import json
from pathlib import Path
import subprocess
import sys
import time

from playwright.sync_api import Error, expect, sync_playwright


machine, executable, family_port, setup_port = sys.argv[1:]
family = f"http://127.0.0.1:{family_port}"
setup = f"http://127.0.0.1:{setup_port}"
root = Path(__file__).resolve().parents[3]


def guest(action):
    cmd = [str(root / "tools/qvm"), "sudo", machine,
           f"cd /tmp/stillwatch && python3 -B t7_guest.py {action}"]
    return subprocess.check_output(cmd, text=True, timeout=15).strip()


def open_page(page, url, message):
    for attempt in range(15):
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=3000)
        except Error:
            time.sleep(0.2)
            continue
        assert response.status == 200, f"{message} (HTTP {response.status})"
        return
    raise SystemExit(f"FAIL {message}")


def fits_phone(page):
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth"), "page scrolls sideways"


def check_family(browser):
    page = browser.new_page(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True)
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    open_page(page, family, "T7 family page did not open on the small phone")
    expect(page.locator("#no-picture")).to_have_text("No camera picture yet.")
    expect(page.locator("#picture")).to_be_hidden()
    guest("stand")
    expect(page.locator("#posture")).to_have_text("Standing")
    expect(page.locator("#phase")).to_have_text("Normal")
    expect(page.locator("#picture")).to_be_visible()
    expect(page.locator("#no-picture")).to_be_hidden()
    assert page.locator("#picture").evaluate("image => image.complete && image.naturalWidth === 16")
    picture = page.request.get(family + "/api/camera.jpg")
    assert picture.status == 200 and picture.headers["content-type"] == "image/jpeg"
    fits_phone(page)
    print("PASS small phone shows the report and the camera picture")

    expect(page.locator("#health")).to_have_text("Last pose is old")
    expect(page.locator("#health")).to_have_attribute("data-health", "caution")
    expect(page.locator("#phase")).to_have_text("Unknown")
    expect(page.locator("#picture")).to_have_attribute("data-old", "true")
    expect(page.get_by_role("heading", name="Day timeline")).to_be_visible()
    expect(page.locator("#timeline")).to_contain_text("Standing")
    expect(page.locator("#alerts")).to_contain_text("812")
    expect(page.locator("#alerts")).to_contain_text("Date unavailable")
    selected_day = page.locator("#day")
    today = selected_day.input_value()
    selected_day.fill("2000-01-01")
    expect(page.locator("#timeline")).to_have_text("No observations for this day.")
    selected_day.fill(today)
    guest("sit")
    expect(page.locator("#posture")).to_have_text("Sitting")
    expect(page.locator("#health")).to_have_text("Pose current")
    expect(page.locator("#timeline")).to_contain_text("Sitting")
    print("PASS old data, live changes, day timeline and prior alerts")

    guest("fall")
    current = json.loads(guest("state"))
    assert current["state"] == 2 and current["incident"] != "0"
    expect(page.locator("#incident")).to_contain_text(current["incident"])
    ok = page.get_by_role("button", name="I'm OK")
    expect(ok).to_be_enabled()
    wrong = str(int(current["incident"]) + 1)
    rejected = page.evaluate("""async incident => {
        const r = await fetch("/api/answer", {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({incident, reply: "FINE"})
        });
        return r.status;
    }""", wrong)
    assert rejected == 409 and json.loads(guest("state"))["incident"] == current["incident"]
    with page.expect_request(lambda r: r.url == family + "/api/answer" and r.method == "POST") as sent:
        ok.tap()
    assert sent.value.post_data_json == {"incident": current["incident"], "reply": "FINE"}
    expect(page.locator("#answer-result")).to_have_text("Your OK was received.")
    assert json.loads(guest("state"))["incident"] == "0"
    expect(ok).to_be_hidden()
    print("PASS button sent FINE with the displayed incident and cleared it")

    guest("fall")
    expect(page.locator("#phase")).to_have_text("Checking")
    expect(page.locator("#health")).to_have_text("No new camera picture")
    expect(page.locator("#health")).to_have_attribute("data-health", "waiting")
    guest("help")
    expect(page.locator("#phase")).to_have_text("Family alert")
    expect(page.locator("#health")).to_have_text("No new camera picture")
    expect(page.locator("#health")).to_have_attribute("data-health", "waiting")
    expect(page.locator("#alerts")).to_contain_text("Family alert")
    expect(page.locator("#answer-result")).to_have_text("")
    expect(ok).to_be_hidden()
    assert page.request.get(family + "/api/setup").status == 404
    assert page.request.get(family + "/private-reference.png").status == 404
    state = page.request.get(family + "/api/state").json()
    assert set(state) == {"state", "incident", "alert", "pose", "health", "day", "timeline", "alerts"}
    assert set(state["pose"]) == {"report", "posture", "object", "fall", "points"}
    assert all(request.startswith(family + "/") for request in requests)
    print("PASS live alert, no setup route or room picture on the family listener")
    page.close()


def check_setup(browser):
    page = browser.new_page(viewport={"width": 430, "height": 932}, is_mobile=True, has_touch=True)
    open_page(page, family, "T7 family page did not open on the large phone")
    expect(page.get_by_role("heading", name="Stillwatch")).to_be_visible()
    fits_phone(page)
    open_page(page, setup, "T7 local setup page did not open")
    fits_phone(page)
    expect(page.get_by_role("button", name="Save setup")).to_be_enabled()
    fits_phone(page)
    page.get_by_role("combobox", name="Zone", exact=True).select_option("BED")
    diagram = page.get_by_role("img", name="Room diagram")
    diagram.scroll_into_view_if_needed()
    rect = diagram.bounding_box()
    for px, py in ((0.22, 0.29), (0.74, 0.30), (0.41, 0.73)):
        page.touchscreen.tap(rect["x"] + rect["width"] * px, rect["y"] + rect["height"] * py)
    page.get_by_role("button", name="Add zone").tap()
    expect(page.locator('#room-diagram polygon[data-zone="BED"]')).to_have_count(1)
    page.get_by_label("Family contact").fill("Alex")
    page.get_by_label("Emergency contact").fill("Sam")
    page.get_by_label("Emergency email").fill("sam@example.com")
    for label, value in (("Quiet hours start", "21:30"), ("Quiet hours end", "06:30"),
                         ("Pose wait in seconds", "12"), ("Answer wait in seconds", "18"),
                         ("Family wait in seconds", "75")):
        page.get_by_label(label).fill(value)
    with page.expect_request(lambda r: r.url == setup + "/api/setup" and r.method == "POST") as sent:
        page.get_by_role("button", name="Save setup").tap()
    body = sent.value.post_data_json
    assert body["contacts"] == {"family": "Alex", "emergency": "Sam", "email": "sam@example.com"}
    assert body["quiet_hours"] == {"start": "21:30", "end": "06:30"}
    assert body["waits"] == {"pose": 12, "answer": 18, "family": 75}
    corners = body["zones"]["BED"][0]
    assert len(corners) == 3
    for coords, expected in zip(corners, ((0.22, 0.29), (0.74, 0.30), (0.41, 0.73))):
        assert all(abs(a - b) < 0.025 for a, b in zip(coords, expected)), coords
    expect(page.locator("#setup-result")).to_have_text("Setup saved.")
    assert page.request.post(setup + "/api/setup", data=body).status == 403
    assert page.request.get(setup + "/api/setup", headers={"Host": "example.com"}).status == 403
    invalid = dict(body, waits={"pose": -1, "answer": 18, "family": 75})
    headers = {"Origin": setup}
    assert page.request.post(setup + "/api/setup", data=invalid, headers=headers).status == 400
    room = json.loads(guest("room"))
    assert room["zones"] == body["zones"] and room["background"] == "private-reference.png"
    assert page.request.get(setup + "/private-reference.png").status == 404

    guest("restart")
    open_page(page, setup, "T7 local setup did not reopen")
    expect(page.get_by_label("Family contact")).to_have_value("Alex")
    expect(page.get_by_label("Quiet hours start")).to_have_value("21:30")
    expect(page.get_by_label("Family wait in seconds")).to_have_value("75")
    expect(page.locator('#room-diagram polygon[data-zone="BED"]')).to_have_count(1)
    open_page(page, family, "T7 family page did not reopen")
    expect(page.locator("#timeline")).to_contain_text("Sitting")
    print("PASS large phone, local zones, contacts, quiet hours, saved waits and history after restart")
    page.close()


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=executable, headless=True,
                                         args=["--mute-audio", "--disable-background-networking"])
    try:
        check_family(browser)
        check_setup(browser)
    finally:
        browser.close()
