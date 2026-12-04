/* Sign-up form: live feedback only. The server (Django) re-checks everything.

   - Student ID / email: asks /signup/check/ which looks at the real database,
     so "Registered" / "Available" is never a frontend guess.
   - Password: shows the five requirements, a Weak / Medium / Strong bar, and
     whether Confirm Password matches. These rules mirror
     apps/accounts/validators.py (keep the two in step).
*/
(function () {
  "use strict";

  var form = document.querySelector("[data-signup-form]");
  if (!form) return;

  var checkUrl = form.getAttribute("data-check-url");
  var DEBOUNCE_MS = 350;
  var EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  function $(selector) { return form.querySelector(selector); }
  var inputs = {
    student_id: $("#id_student_id"),
    email: $("#id_email"),
    password: $("#id_password"),
    confirm_password: $("#id_confirm_password")
  };
  if (!inputs.student_id || !inputs.email || !inputs.password || !inputs.confirm_password) return;

  /* ---------- helpers ---------- */
  function statusEl(name) { return $('[data-status-for="' + name + '"]'); }

  function setStatus(name, kind, text) {
    var el = statusEl(name);
    if (!el) return;
    el.className = "su-status is-" + kind;
    el.querySelector("[data-status-text]").textContent = text || "";
  }

  function setInputState(input, state) { // state: "valid" | "invalid" | ""
    input.classList.toggle("is-valid", state === "valid");
    input.classList.toggle("is-invalid", state === "invalid");
    if (state === "invalid") input.setAttribute("aria-invalid", "true");
    else input.removeAttribute("aria-invalid");
  }

  function hideServerErrors(name) {
    var wrap = form.querySelector('[data-field="' + name + '"]');
    if (!wrap) return;
    wrap.querySelectorAll("[data-server-error]").forEach(function (el) { el.hidden = true; });
  }

  /* ---------- Student ID + email availability ---------- */
  var availability = { student_id: "empty", email: "empty" }; // empty | checking | available | registered | invalid | unknown
  var timers = {};
  var requests = {};   // latest request number per field, so stale answers are ignored
  var controllers = {};
  var labels = { student_id: "Student ID", email: "Email" };

  function applyAvailability(name, status, message) {
    availability[name] = status;
    var input = inputs[name];
    if (status === "available") {
      setStatus(name, "available", "Available");
      setInputState(input, "valid");
    } else if (status === "registered") {
      setStatus(name, "registered", "Registered – this " + labels[name] + " is already in use.");
      setInputState(input, "invalid");
    } else if (status === "invalid") {
      setStatus(name, "invalid", message || "Enter a valid " + labels[name].toLowerCase() + ".");
      setInputState(input, "invalid");
    } else if (status === "checking") {
      setStatus(name, "checking", "Checking…");
      setInputState(input, "");
    } else if (status === "unknown") {
      // The check could not run. Say so honestly; the server still checks on submit.
      setStatus(name, "neutral", "Could not check right now. We will check again when you create the account.");
      setInputState(input, "");
    } else { // empty
      setStatus(name, "neutral", statusEl(name).getAttribute("data-prompt") || "");
      setInputState(input, "");
    }
  }

  function runCheck(name) {
    var value = inputs[name].value.trim();
    var number = (requests[name] || 0) + 1;
    requests[name] = number;
    if (controllers[name]) controllers[name].abort();

    if (!value) { applyAvailability(name, "empty"); return; }
    if (name === "email" && !EMAIL_RE.test(value)) {
      applyAvailability(name, "invalid", "Enter a valid email address.");
      return;
    }

    applyAvailability(name, "checking");
    var controller = ("AbortController" in window) ? new AbortController() : null;
    controllers[name] = controller;

    fetch(checkUrl + "?field=" + encodeURIComponent(name) + "&value=" + encodeURIComponent(value), {
      credentials: "same-origin",
      headers: { "Accept": "application/json" },
      signal: controller ? controller.signal : undefined
    })
      .then(function (response) {
        if (!response.ok) throw new Error("check failed");
        return response.json();
      })
      .then(function (data) {
        if (number !== requests[name]) return; // the user kept typing
        if (data.status === "available" || data.status === "registered" || data.status === "invalid" || data.status === "empty") {
          applyAvailability(name, data.status, data.message);
        } else {
          applyAvailability(name, "unknown");
        }
      })
      .catch(function (error) {
        if (error && error.name === "AbortError") return;
        if (number !== requests[name]) return;
        applyAvailability(name, "unknown");
      });
  }

  function scheduleCheck(name) {
    hideServerErrors(name);
    clearTimeout(timers[name]);
    if (!inputs[name].value.trim()) { runCheck(name); return; }
    applyAvailability(name, "checking");
    timers[name] = setTimeout(function () { runCheck(name); }, DEBOUNCE_MS);
  }

  ["student_id", "email"].forEach(function (name) {
    inputs[name].addEventListener("input", function () { scheduleCheck(name); });
    inputs[name].addEventListener("blur", function () {
      clearTimeout(timers[name]);
      if (availability[name] === "checking" || availability[name] === "empty") runCheck(name);
    });
  });

  /* ---------- Password rules + strength ---------- */
  // Same rules as apps/accounts/validators.py + Django's 8 character minimum.
  var RULES = {
    length: function (p) { return Array.from(p).length >= 8; },
    upper: function (p) { return /\p{Lu}/u.test(p); },
    lower: function (p) { return /\p{Ll}/u.test(p); },
    number: function (p) { return /\p{Nd}/u.test(p); },
    special: function (p) { return /[^\p{L}\p{N}\s]/u.test(p); }
  };
  var RULE_NAMES = Object.keys(RULES);
  var ruleItems = {};
  RULE_NAMES.forEach(function (key) { ruleItems[key] = $('#password-rules [data-rule="' + key + '"]'); });
  var strengthBox = $("[data-strength]");
  var strengthLabel = $("[data-strength-label]");

  function passwordResult(password) {
    var met = {};
    var count = 0;
    RULE_NAMES.forEach(function (key) {
      met[key] = RULES[key](password);
      if (met[key]) count += 1;
    });
    var classes = ["upper", "lower", "number", "special"].filter(function (key) { return met[key]; }).length;
    var level = "";
    if (password) {
      if (count === RULE_NAMES.length) level = "strong";
      else if (met.length && classes >= 2) level = "medium";
      else level = "weak"; // too short, or very little complexity
    }
    return { met: met, allMet: count === RULE_NAMES.length, level: level };
  }

  var STRENGTH_TEXT = { "": "Enter a password", weak: "Weak", medium: "Medium", strong: "Strong" };

  function updatePassword() {
    var result = passwordResult(inputs.password.value);
    RULE_NAMES.forEach(function (key) {
      if (ruleItems[key]) ruleItems[key].classList.toggle("is-met", result.met[key]);
    });
    strengthBox.setAttribute("data-level", result.level);
    strengthLabel.textContent = STRENGTH_TEXT[result.level];
    setInputState(inputs.password, !inputs.password.value ? "" : (result.allMet ? "valid" : "invalid"));
    updateConfirm();
    return result;
  }

  /* ---------- Confirm password ---------- */
  function updateConfirm() {
    var password = inputs.password.value;
    var confirm = inputs.confirm_password.value;
    if (!confirm) {
      setStatus("confirm_password", "neutral", ""); // no misleading success message
      setInputState(inputs.confirm_password, "");
      return false;
    }
    if (password === confirm) {
      setStatus("confirm_password", "match", "Passwords Match");
      setInputState(inputs.confirm_password, "valid");
      return true;
    }
    setStatus("confirm_password", "mismatch", "Passwords do not match");
    setInputState(inputs.confirm_password, "invalid");
    return false;
  }

  inputs.password.addEventListener("input", function () { hideServerErrors("password"); updatePassword(); });
  inputs.confirm_password.addEventListener("input", function () { hideServerErrors("confirm_password"); updateConfirm(); });

  /* ---------- Submit: stop obvious problems early (the server still validates) ---------- */
  form.addEventListener("submit", function (event) {
    var password = passwordResult(inputs.password.value);
    var problem = null;

    if (availability.student_id === "registered" || availability.student_id === "invalid") problem = inputs.student_id;
    else if (availability.email === "registered" || availability.email === "invalid") problem = inputs.email;
    else if (!password.allMet) problem = inputs.password;
    else if (inputs.password.value !== inputs.confirm_password.value) problem = inputs.confirm_password;

    if (problem) {
      event.preventDefault();
      if (problem === inputs.password) setInputState(inputs.password, "invalid");
      if (problem === inputs.confirm_password) updateConfirm();
      problem.focus();
    }
  });

  /* ---------- Initial state (also covers a form re-shown after a server error) ---------- */
  ["student_id", "email"].forEach(function (name) {
    if (inputs[name].value.trim()) runCheck(name);
    else applyAvailability(name, "empty");
  });
  if (inputs.password.value) updatePassword(); else strengthLabel.textContent = STRENGTH_TEXT[""];
  updateConfirm();
})();
