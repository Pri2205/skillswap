/* dash.js - Accounts panel, toast, and the learning-time tracker */
(function () {
  "use strict";

  /* ---------- Profile side panel ---------- */
  var btn = document.getElementById("meBtn");
  var panel = document.getElementById("mePanel");
  var overlay = document.getElementById("meOverlay");

  function setPanel(open) {
    if (!panel) return;
    panel.classList.toggle("open", open);
    overlay.classList.toggle("open", open);
    document.body.classList.toggle("me-open", open);
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  }

  if (btn && panel) {
    btn.addEventListener("click", function () { setPanel(!panel.classList.contains("open")); });
    overlay.addEventListener("click", function () { setPanel(false); });
    var closeBtn = document.getElementById("meClose");
    if (closeBtn) closeBtn.addEventListener("click", function () { setPanel(false); btn.focus(); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && panel.classList.contains("open")) { setPanel(false); btn.focus(); }
    });
  }

  /* ---------- Toast ---------- */
  var toastEl = document.getElementById("toast");
  var toastTimer = null;
  function toast(message) {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, 5000);
  }

  window.skillswapToast = toast;

  /* ---------- Apply server progress to the page ---------- */
  function setText(selector, text) {
    document.querySelectorAll(selector).forEach(function (el) { el.textContent = text; });
  }

  function apply(data) {
    var p = data.progress;
    if (!p) return;
    setText('[data-live="time"]', p.time_text);
    setText('[data-live="current"]', p.current_name);
    setText('[data-live="next"]', p.next_text);

    var fill = document.getElementById("milestoneFill");
    if (fill) fill.style.width = p.fill + "%";
    var avatar = document.getElementById("milestoneAvatar");
    if (avatar) avatar.style.left = p.fill + "%";

    document.querySelectorAll("[data-tier]").forEach(function (el) {
      el.classList.toggle("reached", p.reached_ids.indexOf(el.getAttribute("data-tier")) !== -1);
    });

    if (typeof data.skillpoints === "number") {
      setText("[data-sp]", String(data.skillpoints));
    }
  }

  /* ---------- Time tracker ---------- */
  var tokenMeta = document.querySelector('meta[name="csrf-token"]');
  if (!tokenMeta || !document.getElementById("meBtn")) return;   // only for logged-in pages

  var csrf = tokenMeta.getAttribute("content");
  var busy = false;

  function ping() {
    if (document.visibilityState !== "visible" || busy) return;
    busy = true;
    fetch("/api/ping", {
      method: "POST",
      headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" },
      credentials: "same-origin",
      body: "{}"
    })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        apply(data);
        (data.unlocked || []).forEach(function (u, i) {
          setTimeout(function () {
            toast(u.name + " milestone unlocked: +" + u.points + " SkillPoints");
          }, i * 5200);
        });
      })
      .catch(function () { /* offline: just try again next time */ })
      .then(function () { busy = false; });
  }

  setTimeout(ping, 5000);
  setInterval(ping, 30000);
})();