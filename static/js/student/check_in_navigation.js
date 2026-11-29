/*
 * check_in_navigation.js
 * Next / Previous movement and the progress indicator.
 * Moving between questions never changes which questions were selected.
 */
(function (ns) {
    "use strict";

    function update(state, els) {
        const total = state.questions.length;
        const isLast = state.current === total - 1;

        els.questionCount.textContent = "Question " + (state.current + 1) + " of " + total;
        els.progressBar.style.width = ((state.current + 1) / total) * 100 + "%";

        els.backButton.disabled = state.current === 0 || state.busy;
        els.nextButton.textContent = isLast ? "Submit" : "Next";
        els.nextButton.disabled = state.busy;
    }

    // Returns "blocked" (no answer yet), "moved", or "submit" (last question).
    function next(state) {
        if (!ns.validation.hasMainAnswer(state)) {
            return "blocked";
        }
        if (state.current < state.questions.length - 1) {
            state.current++;
            return "moved";
        }
        return "submit";
    }

    function back(state) {
        if (state.current > 0) {
            state.current--;
            return true;
        }
        return false;
    }

    ns.navigation = { update: update, next: next, back: back };
})(window.SerenifyCheckIn = window.SerenifyCheckIn || {});
