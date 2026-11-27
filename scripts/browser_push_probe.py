"""Probe enrollment using an isolated Chrome profile and a demo patient."""

import argparse, json
from pathlib import Path
from playwright.sync_api import sync_playwright

p = argparse.ArgumentParser()
p.add_argument("--base", required=True)
p.add_argument("--output", type=Path, required=True)
args = p.parse_args()
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    context = browser.new_context(permissions=["notifications"])
    page = context.new_page()
    page.goto(args.base + "/login")
    page.get_by_label("Email address").fill("mira@demo.test")
    page.get_by_label("Password").fill("ClinicDemo!2026")
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.goto(args.base + "/patient/appointments")
    result = page.evaluate("""async () => {
        const info={permission:Notification.permission,secure:isSecureContext,serviceWorker:'serviceWorker' in navigator,push:'PushManager' in window};
        try {
          const registration=await navigator.serviceWorker.register('/sw.js');
          await navigator.serviceWorker.ready;
          const key=document.querySelector('#push').dataset.key.replace(/-/g,'+').replace(/_/g,'/');
          const sub=await Promise.race([registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:Uint8Array.from(atob(key),c=>c.charCodeAt(0))}),new Promise((_,reject)=>setTimeout(()=>reject(new Error('Enrollment timeout after 25 seconds')),25000))]);
          info.subscription='created';
          await sub.unsubscribe();
        } catch(err) {info.subscription=err.name+': '+err.message;}
        return info;
    }""")
    result.update(
        browser=browser.version,
        environment="isolated Windows headless Chrome",
        observed_device_delivery=False,
    )
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
    browser.close()
