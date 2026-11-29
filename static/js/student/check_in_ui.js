/*
 * check_in_ui.js
 * Shared option-row builder so the main question and the follow-up question
 * look exactly the same (same colors and styles as the original check-in).
 */
(function (ns) {
    "use strict";

    const NORMAL_BG = "#f4f5fb";
    const HOVER_BG = "#ecedf9";
    const SELECTED_BG = "#e3e4fb";

    function createOptionLabel(config) {
        // config: { name, value, selected, onSelect }
        const label = document.createElement("label");
        label.className =
            "flex cursor-pointer items-center gap-4 rounded-xl px-5 py-4 transition";
        label.style.backgroundColor = config.selected ? SELECTED_BG : NORMAL_BG;

        label.addEventListener("mouseenter", function () {
            if (!config.selected) {
                label.style.backgroundColor = HOVER_BG;
            }
        });
        label.addEventListener("mouseleave", function () {
            if (!config.selected) {
                label.style.backgroundColor = NORMAL_BG;
            }
        });

        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = config.name;
        radio.value = config.value;
        radio.checked = config.selected;
        radio.className = "h-5 w-5";
        radio.style.accentColor = "#272263";
        radio.addEventListener("change", function () {
            config.onSelect(config.value);
        });

        const text = document.createElement("span");
        text.className = "text-base " + (config.selected ? "font-semibold" : "font-medium");
        text.style.color = "#1f1f5c";
        text.textContent = config.value;

        label.appendChild(radio);
        label.appendChild(text);
        return label;
    }

    ns.ui = { createOptionLabel: createOptionLabel };
})(window.SerenifyCheckIn = window.SerenifyCheckIn || {});
