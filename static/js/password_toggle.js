/* Show/hide password buttons on the Login and Signup pages.
   Each button controls exactly one input (found through aria-controls), so the
   toggles are independent of each other. Passwords always start hidden. */
(function () {
  "use strict";

  function setVisible(button, input, visible) {
    input.type = visible ? "text" : "password";
    button.setAttribute("aria-pressed", visible ? "true" : "false");
    button.setAttribute("aria-label", visible ? "Hide password" : "Show password");
    // Labeled variant ("Show Password" / "Hide Password" next to the eye icon).
    var text = button.querySelector("[data-toggle-label]");
    if (text) text.textContent = visible ? "Hide Password" : "Show Password";
  }

  function init() {
    document.querySelectorAll("[data-password-toggle]").forEach(function (button) {
      var input = document.getElementById(button.getAttribute("aria-controls"));
      if (!input) return;

      setVisible(button, input, false);
      button.addEventListener("click", function () {
        setVisible(button, input, input.type === "password");
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  // Coming back with the browser's Back button can restore the page with a
  // password still showing. Always hide again.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return;
    document.querySelectorAll("[data-password-toggle]").forEach(function (button) {
      var input = document.getElementById(button.getAttribute("aria-controls"));
      if (input) setVisible(button, input, false);
    });
  });
})();
