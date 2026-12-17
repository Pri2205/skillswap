/* change.js - Skimoji fan: swap characters with a bounce */
(function () {
  var data = JSON.parse(document.getElementById("charData").textContent);
  var fan = document.getElementById("fan");
  var base = fan.dataset.base;
  var current = fan.dataset.current;
  var n = data.length;
  var idx = Math.max(0, data.findIndex(function (c) { return c.id === current; }));

  var capName = document.getElementById("capName");
  var capBadge = document.getElementById("capBadge");
  var thumbsBox = document.getElementById("thumbs");
  var charInput = document.getElementById("charInput");
  var saveBtn = document.getElementById("saveBtn");
  var barLabel = document.getElementById("barLabel");
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var cards = [];
  var thumbs = [];

  // ---------- build cards and thumbnails ----------
  data.forEach(function (c, i) {
    var card = document.createElement("button");
    card.type = "button";
    card.className = "fan-card no-tr";
    card.setAttribute("aria-label", c.name);

    var img = document.createElement("span");
    img.className = "fan-img";
    var pic = document.createElement("img");
    pic.src = base + c.id + ".png";
    pic.alt = "";
    pic.draggable = false;
    img.appendChild(pic);

    var traits = document.createElement("span");
    traits.className = "fan-traits";
    c.traits.forEach(function (t, k) {
      var b = document.createElement("span");
      b.className = "fan-trait t" + (k + 1);
      b.textContent = t;
      traits.appendChild(b);
    });
    img.appendChild(traits);
    card.appendChild(img);

    card.addEventListener("click", function () {
      if (dragged) return;
      if (i !== idx) goTo(i);
    });
    card.addEventListener("mouseenter", function () { push(i, true); });
    card.addEventListener("mouseleave", function () { push(i, false); });
    fan.appendChild(card);
    cards.push(card);

    var th = document.createElement("button");
    th.type = "button";
    th.className = "thumb";
    th.setAttribute("aria-label", c.name);
    var tp = document.createElement("img");
    tp.src = base + c.id + ".png";
    tp.alt = "";
    th.appendChild(tp);
    th.addEventListener("click", function () { goTo(i); });
    thumbsBox.appendChild(th);
    thumbs.push(th);
  });

  // ---------- helpers ----------
  function offsetOf(i) {
    var d = (i - idx) % n;
    if (d > n / 2) d -= n;
    if (d < -n / 2) d += n;
    return d;
  }

  // hover par us taraf ke baaki cards thoda door hat jate hain (BounceCards jaisa)
  function push(i, on) {
    var d = offsetOf(i);
    if (d === 0) return;
    var sign = d > 0 ? 1 : -1;
    cards.forEach(function (el, j) {
      var dj = offsetOf(j);
      var same = (dj > 0 ? 1 : -1) === sign && Math.abs(dj) > Math.abs(d);
      el.style.setProperty("--px", on && same ? sign * 26 + "px" : "0px");
    });
  }

  function layout() {
    var w = cards[0].offsetWidth;
    var reach = window.innerWidth < 560 ? 1 : 2;
    var X = [0, 0.80 * w, 1.30 * w];
    var R = [0, 7, 13];
    var S = [1.12, 0.92, 0.78];

    cards.forEach(function (el, i) {
      var d = offsetOf(i);
      var a = Math.abs(d);
      var sign = d > 0 ? 1 : -1;
      var visible = a <= reach;
      var k = Math.min(a, 2);

      if (visible) {
        el.style.setProperty("--x", sign * X[k] + "px");
        el.style.setProperty("--r", (d === 0 ? 0 : sign * R[k]) + "deg");
        el.style.setProperty("--s", S[k]);
        el.style.zIndex = 10 - a;
      } else {
        el.style.setProperty("--x", sign * (X[2] + w * 0.5) + "px");
        el.style.setProperty("--r", sign * R[2] + "deg");
        el.style.setProperty("--s", 0.5);
        el.style.zIndex = 0;
      }
      el.style.setProperty("--px", "0px");
      el.classList.toggle("is-active", d === 0);
      el.classList.toggle("is-hidden", !visible);
      el.tabIndex = visible ? 0 : -1;
      el.setAttribute("aria-hidden", visible ? "false" : "true");
      if (d === 0) el.setAttribute("aria-current", "true"); else el.removeAttribute("aria-current");
    });

    var c = data[idx];
    var same = c.id === current;
    capName.textContent = c.name;
    capBadge.hidden = !same;
    charInput.value = c.id;
    saveBtn.disabled = same;
    barLabel.textContent = same ? "This is your current Skimoji" : "Selected: " + c.name;

    thumbs.forEach(function (t, i) { t.classList.toggle("on", i === idx); });
    var on = thumbs[idx];
    var box = thumbsBox;
    box.scrollTo({ left: on.offsetLeft - box.clientWidth / 2 + on.offsetWidth / 2,
                   behavior: reduce ? "auto" : "smooth" });
  }

  function goTo(i) { idx = ((i % n) + n) % n; layout(); }
  function go(delta) { goTo(idx + delta); }

  // ---------- controls ----------
  document.getElementById("prevBtn").addEventListener("click", function () { go(-1); });
  document.getElementById("nextBtn").addEventListener("click", function () { go(1); });

  document.addEventListener("keydown", function (e) {
    if (e.key === "ArrowLeft") { go(-1); e.preventDefault(); }
    if (e.key === "ArrowRight") { go(1); e.preventDefault(); }
  });

  // swipe / drag
  var startX = null, dragged = false;
  fan.addEventListener("pointerdown", function (e) { startX = e.clientX; dragged = false; });
  fan.addEventListener("pointerup", function (e) {
    if (startX === null) return;
    var dx = e.clientX - startX;
    startX = null;
    if (Math.abs(dx) > 45) {
      dragged = true;
      go(dx < 0 ? 1 : -1);
      setTimeout(function () { dragged = false; }, 0);
    }
  });
  fan.addEventListener("pointercancel", function () { startX = null; });

  fan.addEventListener("contextmenu", function (e) { e.preventDefault(); });
  window.addEventListener("resize", layout);

  // ---------- first layout + pop-in (BounceCards jaisa) ----------
  layout();
  cards.forEach(function (el, i) {
    var a = Math.abs(offsetOf(i));
    var reach = window.innerWidth < 560 ? 1 : 2;
    if (a <= reach && !reduce) {
      el.classList.add("enter");
      el.style.setProperty("--delay", (0.35 + a * 0.12) + "s");
      el.addEventListener("animationend", function () { el.classList.remove("enter"); }, { once: true });
    }
  });
  requestAnimationFrame(function () {
    requestAnimationFrame(function () {
      cards.forEach(function (el) { el.classList.remove("no-tr"); });
    });
  });
})();