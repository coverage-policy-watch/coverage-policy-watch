// "Copy citation": puts the citation text on the clipboard. Nothing is sent anywhere.
(function () {
  Array.prototype.forEach.call(document.querySelectorAll("button.copy"), function (button) {
    var source = document.getElementById(button.dataset.copy);
    var said = button.parentNode.querySelector(".copied");
    if (!source || !navigator.clipboard) return; // without a clipboard, the text stays selectable
    button.hidden = false;
    button.addEventListener("click", function () {
      navigator.clipboard.writeText(source.textContent).then(
        function () { said.textContent = "Copied."; },
        function () { said.textContent = "Could not copy. Select the text above and copy it."; }
      );
    });
  });
})();
