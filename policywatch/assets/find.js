// Narrows a list of insurers or policies that is already on the page.
// Nothing typed here is sent anywhere, stored, or put in the page address.
(function () {
  var form = document.querySelector("form.find");
  if (!form) return;
  var list = document.getElementById(form.dataset.target);
  var box = form.querySelector("input");
  var found = form.querySelector(".found");
  var fold = list.closest("details");
  var items = Array.prototype.slice.call(list.querySelectorAll("[data-find]"));
  var groups = Array.prototype.slice.call(list.querySelectorAll(".group"));
  var small = ["and", "of", "the", "insurance", "health", "plan", "plans"];
  var label = fold && fold.querySelector("summary");
  var all = label && label.textContent;
  var opened = false;

  function words(text) {
    return text.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim().split(" ").filter(Boolean);
  }

  function apply() {
    var typed = words(box.value);
    // "Health" and the like are in many names; use them only when nothing else was typed.
    var asked = typed.filter(function (word) { return small.indexOf(word) === -1; });
    if (!asked.length) asked = typed;
    var count = 0;
    items.forEach(function (item) {
      var known = " " + item.dataset.find;
      var match = asked.every(function (word) { return known.indexOf(" " + word) !== -1; });
      item.hidden = !match;
      if (match) count += 1;
    });
    groups.forEach(function (group) { group.hidden = !group.querySelector("[data-find]:not([hidden])"); });
    if (fold && asked.length && !fold.open) { fold.open = true; opened = true; }
    if (fold && !asked.length && opened) { fold.open = false; opened = false; }
    if (label) label.textContent = asked.length ? "Matching insurers" : all;
    found.textContent = !asked.length ? ""
      : count ? count + (count === 1 ? " match" : " matches")
      : "No match. Try a shorter name. The insurer may not be on this site yet.";
  }

  form.hidden = false;
  form.addEventListener("input", apply);
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var first = list.querySelector("[data-find]:not([hidden]) a");
    if (box.value.trim() && first) first.focus();
  });
  if (box.value) apply();
})();
