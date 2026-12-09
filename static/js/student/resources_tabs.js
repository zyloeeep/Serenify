/*
 * resources_tabs.js
 * Filter tabs on the Resources page (All / Quotes / Inspirational Messages / Helplines).
 * All content is already in the page. The buttons only show or hide the sections,
 * so without JavaScript everything is simply visible.
 */
(function () {
    "use strict";

    var tabs = Array.prototype.slice.call(document.querySelectorAll("#resource-tabs [role=tab]"));
    var sections = Array.prototype.slice.call(document.querySelectorAll("[data-kind]"));
    if (!tabs.length || !sections.length) {
        return;
    }

    function select(filter) {
        tabs.forEach(function (tab) {
            tab.setAttribute("aria-selected", tab.dataset.filter === filter ? "true" : "false");
            tab.tabIndex = tab.dataset.filter === filter ? 0 : -1;
        });
        sections.forEach(function (section) {
            var show = filter === "all" || section.dataset.kind === filter;
            section.classList.toggle("hidden", !show);
        });
        try { sessionStorage.setItem("resourcesTab", filter); } catch (e) { /* storage may be blocked */ }
    }

    tabs.forEach(function (tab, index) {
        tab.addEventListener("click", function () { select(tab.dataset.filter); });
        // Arrow keys move between tabs.
        tab.addEventListener("keydown", function (event) {
            var next = null;
            if (event.key === "ArrowRight") { next = tabs[(index + 1) % tabs.length]; }
            if (event.key === "ArrowLeft") { next = tabs[(index - 1 + tabs.length) % tabs.length]; }
            if (next) {
                event.preventDefault();
                next.focus();
                select(next.dataset.filter);
            }
        });
    });

    var saved = "all";
    try { saved = sessionStorage.getItem("resourcesTab") || "all"; } catch (e) { saved = "all"; }
    var valid = tabs.some(function (tab) { return tab.dataset.filter === saved; });
    select(valid ? saved : "all");
})();
