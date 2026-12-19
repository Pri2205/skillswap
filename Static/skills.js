/* skills.js - add / remove skills (Explore, My Learning, My Teaching) */
(function () {
  "use strict";
  var meta = document.querySelector('meta[name="csrf-token"]');
  var csrf = meta ? meta.getAttribute("content") : "";

  function say(msg) { if (window.skillswapToast) window.skillswapToast(msg); }

  function send(payload) {
    return fetch("/api/my-skills", {
      method: "POST",
      headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(payload)
    }).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "Something went wrong." }; });
    }).catch(function () { return { ok: false, error: "No internet connection." }; });
  }

  // Explore: + Learn / + Teach buttons
  document.querySelectorAll(".skill-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var on = btn.getAttribute("aria-pressed") === "true";
      var kind = btn.getAttribute("data-kind");
      btn.disabled = true;
      send({ skill_id: btn.getAttribute("data-id"), kind: kind, op: on ? "remove" : "add" })
        .then(function (res) {
          btn.disabled = false;
          if (!res.ok) { say(res.error || "Could not save."); return; }
          var nowOn = !on;
          // same skill may appear in more than one list on the page
          document.querySelectorAll('.skill-btn[data-id="' + btn.getAttribute("data-id") + '"][data-kind="' + kind + '"]')
            .forEach(function (b) {
              b.setAttribute("aria-pressed", nowOn ? "true" : "false");
              b.textContent = nowOn ? (kind === "learn" ? "\u2713 Learning" : "\u2713 Teaching")
                                    : (kind === "learn" ? "+ Learn" : "+ Teach");
            });
          say(nowOn ? res.name + " added to My " + (kind === "learn" ? "Learning" : "Teaching")
                    : res.name + " removed");
        });
    });
  });

  // My Learning / My Teaching: remove chip
  document.querySelectorAll(".chip-remove").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var msg = btn.getAttribute("data-kind") === "teach"
        ? "Remove this skill? Content you added for it will be deleted too." : "Remove this skill?";
      if (!window.confirm(msg)) return;
      send({ skill_id: btn.getAttribute("data-id"), kind: btn.getAttribute("data-kind"), op: "remove" })
        .then(function (res) { if (res.ok) window.location.reload(); else say(res.error || "Could not remove."); });
    });
  });

  // My Learning / My Teaching: add form
  var form = document.getElementById("addSkillForm");
  if (form) {
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var input = document.getElementById("skillName");
      send({
        name: input.value, category: document.getElementById("skillCategory").value,
        kind: form.getAttribute("data-kind"), op: "add"
      }).then(function (res) { if (res.ok) window.location.reload(); else say(res.error || "Could not add."); });
    });
  }
})();