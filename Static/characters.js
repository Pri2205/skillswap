/* characters.js - choose your Skimoji page */
(function () {
  var stage = document.getElementById("pickStage");
  var form  = document.getElementById("pickForm");
  var btn   = document.getElementById("pickBtn");
  var label = document.getElementById("pickLabel");
  var folderBtn = document.getElementById("folderBtn");
  if (!form || !stage) return;

  var cards = Array.prototype.slice.call(form.querySelectorAll(".char-card"));

  /* ---------- select / continue button ---------- */
  function refresh() {
    var checked = form.querySelector('input[name="character"]:checked');
    btn.disabled = !checked;
    label.textContent = checked ? "Selected: " + checked.dataset.name : "Pick a character to continue";
  }
  form.addEventListener("change", refresh);
  refresh();

  cards.forEach(function (card) {
    card.addEventListener("contextmenu", function (e) { e.preventDefault(); });
    card.addEventListener("dragstart", function (e) { e.preventDefault(); });
  });

  /* ---------- folder: click par saare cards apni jagah par bikhar jate hain ---------- */
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var alreadyChose = !!form.querySelector('input[name="character"]:checked');
  var canAnimate = !!(cards[0] && cards[0].animate);

  function openFolder(viaKeyboard) {
    if (!stage.classList.contains("intro")) return;
    stage.classList.add("opened");
    stage.classList.remove("intro");          // grid ab apni asli jagah par aa gaya

    if (canAnimate && !reduce) {
      var fr = folderBtn.getBoundingClientRect();
      var cx = fr.left + fr.width / 2;
      var cy = fr.top + fr.height / 2;

      cards.forEach(function (card, i) {
        var r = card.getBoundingClientRect();
        var dx = cx - (r.left + r.width / 2);
        var dy = cy - (r.top + r.height / 2);
        var spin = Math.round(Math.random() * 50 - 25);

        card.animate(
          [
            { transform: "translate(" + dx + "px, " + dy + "px) scale(0.15) rotate(" + spin + "deg)", opacity: 0 },
            { transform: "none", opacity: 1 }
          ],
          {
            duration: 760,
            delay: 250 + i * 45,                     // ek ek karke nikalte hain
            easing: "cubic-bezier(0.34, 1.45, 0.64, 1)",   // thoda bounce
            fill: "backwards"
          }
        );
      });
    }

    if (viaKeyboard && cards[0]) {
      cards[0].querySelector("input").focus({ preventScroll: true });
    }
  }

  if (folderBtn) {
    folderBtn.addEventListener("click", function (e) { openFolder(e.detail === 0); });
  }

  /* jisne pehle se character chuna hai (badalne aaya hai) usko seedha grid dikhao */
  if (alreadyChose || reduce) {
    stage.classList.remove("intro");
    stage.classList.add("opened");
  }
})();