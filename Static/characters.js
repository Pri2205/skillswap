/* characters.js - choose your Skimoji page */
(function () {
  var stage = document.getElementById("pickStage");
  var form  = document.getElementById("pickForm");
  var btn   = document.getElementById("pickBtn");
  var label = document.getElementById("pickLabel");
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
})();