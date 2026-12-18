// Filters for the changes page. Everything runs in the browser; nothing is sent anywhere.
(function () {
  var form = document.getElementById("filters");
  var feed = document.getElementById("feed");
  if (!form || !feed) return;
  var items = Array.prototype.slice.call(feed.querySelectorAll(".change"));
  var shown = document.getElementById("shown");
  var none = document.getElementById("none");
  var fields = ["insurer", "topic", "mentions", "year", "show", "q"];

  var index = null; // searchable text of each change, loaded the first time someone searches
  var asked = false;
  var more = document.getElementById("more");
  var STEP = 25; // changes shown before "Show more"
  var limit = STEP;

  function loadIndex() {
    if (asked) return;
    asked = true;
    fetch("../search.json")
      .then(function (reply) {
        if (!reply.ok) throw new Error(reply.status);
        return reply.json();
      })
      .then(function (data) { index = data; apply(); })
      .catch(function () { asked = false; shown.textContent = "Search could not load. Reload the page to try again."; });
  }

  function read() {
    var state = {};
    fields.forEach(function (name) { state[name] = form.elements[name].value.trim(); });
    return state;
  }

  function apply() {
    var state = read();
    var needle = state.q.toLowerCase().replace(/\s+/g, " ");
    if (needle && !index) {
      shown.textContent = "Searching";
      loadIndex();
      return;
    }
    var count = 0;
    items.forEach(function (item) {
      var data = item.dataset;
      var ok =
        (!state.insurer || data.insurer === state.insurer) &&
        (!state.topic || data.topic.split(" ").indexOf(state.topic) !== -1) &&
        (!state.mentions || data.mentions.split(" ").indexOf(state.mentions) !== -1) &&
        (!state.year || data.year === state.year) &&
        (state.show !== "criteria" || data.kind === "criteria") &&
        (state.show !== "checked" || data.checked === "yes") &&
        (!needle || !index || (index[data.key] || "").indexOf(needle) !== -1);
      if (ok) count += 1;
      item.hidden = !ok || count > limit;
    });
    var seen = Math.min(count, limit);
    more.hidden = count <= limit;
    more.textContent = "Show " + Math.min(STEP, count - seen) + " more";
    shown.textContent = (count === items.length
      ? "All " + items.length + " changes"
      : count + " of " + items.length + " changes match") + (seen < count ? ". Showing the first " + seen + "." : "");
    none.hidden = count !== 0;
    // The search words stay out of the address, and so out of the browser's history.
    var query = fields
      .filter(function (name) { return name !== "q" && state[name]; })
      .map(function (name) { return name + "=" + encodeURIComponent(state[name]); })
      .join("&");
    history.replaceState(null, "", query ? "#" + query : location.pathname);
  }

  // Restore filters from the address, so a filtered view can be shared or bookmarked.
  function restore() {
    location.hash.slice(1).split("&").forEach(function (pair) {
      var parts = pair.split("=");
      if (parts[0] !== "q" && fields.indexOf(parts[0]) !== -1) {
        form.elements[parts[0]].value = decodeURIComponent(parts[1] || "");
      }
    });
  }

  restore();
  // A row of the timeline links to "#insurer=...": show that insurer's whole list.
  window.addEventListener("hashchange", function () {
    if (location.hash.indexOf("=") === -1) return;
    form.reset();
    limit = STEP;
    restore();
    apply();
    var list = document.getElementById("list");
    list.focus({ preventScroll: true });
    list.scrollIntoView();
  });

  // On a phone the timeline is many screens tall, so start with it folded.
  var chart = document.getElementById("chart");
  if (chart && window.matchMedia("(max-width: 40rem)").matches) chart.open = false;

  form.hidden = false;
  form.addEventListener("input", function () { limit = STEP; apply(); });
  more.addEventListener("click", function () {
    var before = limit;
    limit += STEP;
    apply();
    var next = items.filter(function (item) { return !item.hidden; })[before];
    if (next) next.querySelector("a").focus();
  });
  form.addEventListener("submit", function (event) { event.preventDefault(); });
  form.addEventListener("reset", function () { limit = STEP; setTimeout(apply, 0); });
  apply();
})();
