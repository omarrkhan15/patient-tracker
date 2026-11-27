"use strict";
const $ = (selector) => document.querySelector(selector);
const menu = $("#menubtn");
if (menu) menu.addEventListener("click", () => {
  const open = $("#workspace-nav").classList.toggle("open");
  menu.setAttribute("aria-expanded", String(open));
});
const invalid = $('[aria-invalid="true"], .form-error');
if (invalid) invalid.focus();
const search = $("#live-search");
if (search && "fetch" in window) {
  const input = $("#query");
  let timer, sequence = 0;
  async function refresh(url, revision) {
    try {
      const response = await fetch(url, {
        headers: {
          "X-Fragment": "patients"
        }
      });
      if (revision !== sequence) return;
      if (response.redirected) {
        location.assign(response.url);
        return;
      }
      if (!response.ok) throw new Error();
      const html = await response.text();
      if (revision !== sequence) return;
      $("#patient-results").innerHTML = html;
      history.replaceState(null, "", url);
    } catch {
      if (revision === sequence) $("#patient-results").textContent = "Search unavailable. Use Search to retry.";
    }
  }
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const revision = ++sequence;
    const url = new URL(search.action || location.href);
    url.search = new URLSearchParams({
      q: input.value
    }).toString();
    timer = setTimeout(() => refresh(url, revision), 180);
  });
}
const upload = $("#upload");
if (upload) upload.addEventListener("submit", (event) => {
  event.preventDefault();
  const status = $("#upload-status");
  const file = $("#id_file").files[0];
  if (!file) return;
  if (file.size > 10000000) {
    status.textContent = "The file exceeds 10 MB (10,000,000 bytes).";
    $("#id_file").focus();
    return;
  }
  const button = upload.querySelector("button");
  const req = new XMLHttpRequest();
  req.open("POST", location.pathname);
  req.upload.onprogress = (e) => {
    status.textContent = e.lengthComputable ? "Uploading " + Math.round(100 * e.loaded / e.total) + "%…" : "Uploading…";
  };
  req.onload = () => {
    button.disabled = false;
    const doc = new DOMParser().parseFromString(req.responseText, "text/html");
    const error = doc.querySelector(".err");
    if (error || req.status >= 400) {
      status.textContent = error ? error.textContent : "Upload failed. Select Upload report to retry.";
      $("#id_file").focus();
    } else if (doc.querySelector("#upload")) {
      document.querySelector("main").replaceWith(doc.querySelector("main"));
      // A fresh GET makes the next upload fully interactive without replaying this POST.
      const message = document.querySelector(".flash");
      if (message) sessionStorage.setItem("report-flash", message.textContent);
      location.replace(location.pathname);
    } else {
      location.assign(req.responseURL);
    }
  };
  req.onerror = () => {
    button.disabled = false;
    status.textContent = "Connection lost. Select Upload report to retry.";
  };
  button.disabled = true;
  req.send(new FormData(upload));
});
if (upload && sessionStorage.getItem("report-flash")) {
  $("#upload-status").textContent = sessionStorage.getItem("report-flash");
  sessionStorage.removeItem("report-flash");
}
const pushButton = $("#push");
if (pushButton) {
  const status = $("#push-status");
  const available = window.isSecureContext && "Notification" in window && "serviceWorker" in navigator && "PushManager" in window;
  const post = (url, body) => fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": $("[name=csrfmiddlewaretoken]").value
    },
    body: JSON.stringify(body)
  });
  async function initialize() {
    if (!available) {
      status.textContent = "Reminders unavailable in this browser. Use a supported browser on HTTPS or localhost.";
      pushButton.disabled = true;
      return;
    }
    status.textContent = Notification.permission === "denied" ? "Blocked. Allow notifications in your browser settings." : "Reminders are off for this browser.";
    if (Notification.permission === "denied") {
      pushButton.disabled = true;
      return;
    }
    if (Notification.permission === "granted") {
      const registration = await navigator.serviceWorker.getRegistration("/");
      const sub = registration && await registration.pushManager.getSubscription();
      if (sub) {
        const res = await post("/patient/reminders/status", {
          endpoint: sub.endpoint
        });
        if (res.ok && (await res.json()).enabled) {
          status.textContent = "Reminders enabled on this browser.";
          pushButton.disabled = true;
        }
      }
    }
  }
  initialize().catch(() => {
    status.textContent = "Could not check reminder status. Try enabling again.";
  });
  pushButton.addEventListener("click", async () => {
    pushButton.disabled = true;
    try {
      if (await Notification.requestPermission() !== "granted") {
        pushButton.disabled = false;
        await initialize();
        return;
      }
      await navigator.serviceWorker.register("/sw.js");
      const worker = await navigator.serviceWorker.ready;
      const key = pushButton.dataset.key.replace(/-/g, "+").replace(/_/g, "/");
      const sub = await worker.pushManager.getSubscription() || await worker.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: Uint8Array.from(atob(key), c => c.charCodeAt(0))
      });
      const res = await post("/patient/reminders/enable", sub.toJSON());
      if (!res.ok || res.redirected) throw new Error();
      status.textContent = "Reminders enabled on this browser.";
    } catch {
      pushButton.disabled = false;
      status.textContent = "Could not enable reminders. Check browser permission and try again.";
    }
  });
}
