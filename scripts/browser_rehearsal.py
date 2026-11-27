"""Optional browser rehearsal. Use a disposable seeded demo and its Mailpit inbox."""

import argparse
import json
import re
import time
import uuid
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright, expect

parser = argparse.ArgumentParser()
parser.add_argument("--base", required=True)
parser.add_argument("--inbox", required=True)
parser.add_argument("--channel", default="chrome")
parser.add_argument("--evidence", type=Path, required=True)
args = parser.parse_args()
args.evidence.mkdir(parents=True, exist_ok=True)
unique = uuid.uuid4().hex[:8]
alias = f"rehearsal-{unique}@example.test"
password = "RehearsalDemo!2026"
sample = Path(__file__).resolve().parents[1] / "docs/fixtures/fictional-lab.pdf"


def capture(page, name):
    page.screenshot(path=str(args.evidence / (name + ".png")), full_page=True)


def message(recipient):
    for _ in range(12):
        result = requests.get(args.inbox + "/api/v1/messages", timeout=5).json()
        for row in result["messages"]:
            if any(entry["Address"].lower() == recipient for entry in row["To"]):
                return requests.get(args.inbox + "/api/v1/message/" + row["ID"], timeout=5).json()[
                    "Text"
                ]
        time.sleep(0.3)
    raise RuntimeError("Email not found in Mailpit")


def sign(page, email, pw):
    page.goto(args.base + "/login")
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(pw)
    page.get_by_role("button", name="Sign in", exact=True).click()


def no_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel=args.channel, headless=True)
    desktop = browser.new_context(
        viewport={"width": 1440, "height": 960}, timezone_id="Asia/Karachi"
    )
    mobile = browser.new_context(viewport={"width": 360, "height": 800}, timezone_id="Asia/Karachi")
    staff = browser.new_context(viewport={"width": 1280, "height": 900}, timezone_id="Asia/Karachi")
    dr, pt, admin = desktop.new_page(), mobile.new_page(), staff.new_page()
    dr.goto(args.base + "/login")
    capture(dr, "sign-in")
    pt.goto(args.base + "/login")
    no_overflow(pt)
    pt.get_by_role("link", name="Create patient account").click()
    pt.get_by_label("Email address").fill(alias)
    pt.get_by_label("Password").fill(password)
    signup_started = time.perf_counter()
    pt.get_by_role("button", name="Email verification code").click()
    pt.wait_for_url("**/verify")
    verify_shown = time.perf_counter()
    code = re.search(r"\b\d{6}\b", message(alias))[0]
    inbox_read = time.perf_counter()
    pt.get_by_label("Verification code").fill(code)
    pt.get_by_role("button", name="Verify account").click()
    pt.get_by_label("Full name").fill("Rehearsal Patient")
    pt.get_by_label("Allergies").fill("None reported")
    pt.get_by_label("Current medicines").fill("Fictional medicine")
    pt.get_by_role("button", name="Save profile").click()
    ptid = pt.locator(".identity code").inner_text()
    expect(pt.get_by_text("Awaiting doctor assignment")).to_be_visible()
    no_overflow(pt)
    sign(admin, "admin@demo.test", "ClinicDemo!2026")
    admin.get_by_role("link", name="Assign doctor", exact=True).first.click()
    admin.get_by_label("Search name or patient ID").fill(ptid)
    admin.get_by_role("button", name="Search").click()
    admin.get_by_role("link", name="Assign doctor", exact=True).click()
    admin.get_by_label("Dedicated doctor").select_option(label="Dr Noor")
    admin.get_by_role("button", name="Save assignment").click()
    expect(admin.get_by_role("status")).to_contain_text("Dr Noor")
    pt.reload()
    expect(pt.get_by_text("Dr Noor", exact=True)).to_be_visible()

    def nav(page, label):
        if page.locator("#menubtn").is_visible():
            page.get_by_role("button", name="Menu", exact=True).click()
        page.locator("#workspace-nav").get_by_role("link", name=label).click()

    nav(pt, "Lab reports")
    pt.get_by_label("Select a lab report").set_input_files(sample)
    pt.get_by_role("button", name="Upload report").click()
    expect(pt.get_by_role("link", name=sample.name)).to_be_visible()
    nav(pt, "Appointments")
    pt.locator(".slots a").last.click()
    pt.get_by_role("button", name="Confirm booking").click()
    expect(pt.get_by_text("Booked", exact=True)).to_be_visible()
    no_overflow(pt)
    sign(dr, "noor@demo.test", "ClinicDemo!2026")
    dr.get_by_label("Search name or patient ID").fill(ptid)
    expect(dr.locator("#patient-results .count")).to_have_text("1 patient")
    dr.get_by_role("link", name="Rehearsal Patient").click()
    dr.get_by_role("link", name="Reports", exact=True).click()
    expect(dr.get_by_text("New", exact=True)).to_be_visible()
    link = dr.get_by_role("link", name=sample.name)
    file = desktop.request.get(args.base + link.get_attribute("href"))
    assert file.body() == sample.read_bytes()
    dr.reload()
    expect(dr.get_by_text("New", exact=True)).to_have_count(0)
    dr.get_by_role("link", name="History", exact=True).click()
    expect(dr.get_by_text("New", exact=True)).to_be_visible()
    dr.get_by_role("link", name="Add visit").click()
    dr.get_by_label("Diagnosis").fill("Fictional follow-up")
    dr.get_by_label("Notes").fill("Reviewed the sample report together.")
    dr.get_by_label("Prescription").fill("None prescribed")
    dr.get_by_role("button", name="Save visit").click()
    expect(dr.get_by_text("Reviewed the sample report together.")).to_be_visible()
    doctor_url = dr.url
    capture(dr, "doctor-saved-visit")
    nav(pt, "Past visits")
    pt.get_by_role("link", name="Fictional follow-up").click()
    assert pt.url == doctor_url
    expect(pt.get_by_text("Reviewed the sample report together.")).to_be_visible()
    expect(pt.locator(".byline")).to_contain_text("Dr Noor")
    no_overflow(pt)
    capture(pt, "patient-same-visit-360")
    admin.goto(args.base + "/admin/usage")
    capture(admin, "usage")
    assert admin.locator("tbody tr td:nth-child(2)").all_inner_texts() == ["1", "0", "2"]
    result = {
        "browser": browser.version,
        "channel": args.channel,
        "patient_viewport": "360x800",
        "doctor_viewport": "1440x960",
        "same_visit_path": doctor_url.removeprefix(args.base),
        "patient_id": ptid,
        "smtp_otp": "received in Mailpit and verified",
        "signup_to_verification_page_ms": round(1000 * (verify_shown - signup_started), 1),
        "mailpit_lookup_and_read_ms": round(1000 * (inbox_read - verify_shown), 1),
        "report": "exact PDF bytes reopened as doctor",
        "booking": "confirmed",
        "usage": [1, 0, 2],
    }
    (args.evidence / "browser.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
    browser.close()
