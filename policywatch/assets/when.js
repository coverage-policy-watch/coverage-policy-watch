// "Which version on a date?": finds the row of the versions table that holds a date.
// Everything runs in the browser; the date is not sent anywhere or put in the address.
(function () {
  var form = document.getElementById("when");
  var table = document.getElementById("versions");
  if (!form || !table) return;
  var input = document.getElementById("when-date");
  var out = document.getElementById("when-out");
  var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
  var first = rows[0].dataset.from;
  var last = rows[rows.length - 1].dataset.to;

  function words(day) { // "20261217" -> "Dec 17, 2026"
    var d = new Date(Date.UTC(+day.slice(0, 4), +day.slice(4, 6) - 1, +day.slice(6, 8)));
    return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
  }

  function apply() {
    rows.forEach(function (row) { row.classList.remove("hit"); });
    var day = input.value.replace(/-/g, "");
    if (day.length !== 8) { out.textContent = ""; return; }
    if (day < first) { out.textContent = "Not known. The oldest saved copy is from " + words(first) + "."; return; }
    if (day > last) { out.textContent = "Not known yet. The policy was last read on " + words(last) + "."; return; }
    // A gap row wins over the version rows at its edges: on those days the copies disagree.
    var hit = rows.filter(function (row) { return row.dataset.kind === "gap" && day > row.dataset.from && day < row.dataset.to; })[0]
      || rows.filter(function (row) { return day >= row.dataset.from && day <= row.dataset.to; })[0];
    if (!hit) {
      out.textContent = "Not known. No saved copy covers that date.";
      return;
    }
    hit.classList.add("hit");
    out.textContent = hit.dataset.kind === "gap"
      ? "Not known. The policy changed sometime between " + words(hit.dataset.from) + " and " + words(hit.dataset.to) + ". The highlighted row links to that change."
      : (hit.dataset.from === hit.dataset.to ? "The saved copy from " + words(hit.dataset.from) + " shows one version." : "The saved copies show one version from " + words(hit.dataset.from) + " to " + words(hit.dataset.to) + ".") + " It is highlighted below.";
  }

  form.hidden = false;
  input.addEventListener("input", apply);
  form.addEventListener("submit", function (event) { event.preventDefault(); });
})();
