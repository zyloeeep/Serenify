document.addEventListener("DOMContentLoaded", () => {
  // Ask before destructive actions (e.g. cancelling a follow-up).
  document.querySelectorAll("[data-confirm]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      if (!confirm(btn.dataset.confirm)) e.preventDefault();
    });
  });

  // Create form: picking a student reloads the page for that student so the
  // list of their check-ins can be offered. Nothing is submitted.
  const form = document.getElementById("followup-form");
  const baseUrl = form && form.dataset.baseUrl;
  const select = document.querySelector("#student-field select");
  if (baseUrl && select) {
    select.addEventListener("change", () => {
      const url = new URL(baseUrl, window.location.origin);
      if (select.value) url.searchParams.set("student", select.value);
      window.location.assign(url.toString());
    });
  }
});
