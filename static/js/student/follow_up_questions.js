/*
 * follow_up_questions.js
 * Optional, conditional follow-up question behavior.
 *  - Shown only when the main answer is one of the question's trigger answers.
 *  - Never counts toward the five main questions.
 *  - Can be skipped, or answered with "Prefer not to say".
 *  - Cleared automatically when the main answer no longer triggers it.
 */
(function (ns) {
    "use strict";

    function sync(state) {
        state.questions.forEach(function (question, index) {
            if (!ns.validation.isFollowUpTriggered(question, state.answers[index])) {
                state.followUpAnswers[index] = "";
                state.followUpSkipped[index] = false;
            }
        });
    }

    function makeTextButton(text, onClick) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = text;
        button.className = "text-sm font-medium underline";
        button.style.color = "#272263";
        button.addEventListener("click", onClick);
        return button;
    }

    function render(container, state, onChange) {
        const index = state.current;
        const question = state.questions[index];

        container.innerHTML = "";

        if (!ns.validation.isFollowUpTriggered(question, state.answers[index])) {
            container.classList.add("hidden");
            return;
        }
        container.classList.remove("hidden");

        const followUp = question.follow_up;

        const title = document.createElement("h3");
        title.className = "text-base font-bold";
        title.style.color = "#1f1f5c";
        title.textContent = followUp.title;
        container.appendChild(title);

        if (followUp.description) {
            const description = document.createElement("p");
            description.className = "mt-1 text-sm text-gray-500";
            description.textContent = followUp.description;
            container.appendChild(description);
        }

        if (state.followUpSkipped[index]) {
            const skipped = document.createElement("p");
            skipped.className = "mt-3 text-sm text-gray-500";
            skipped.textContent = "You skipped this question. ";
            skipped.appendChild(makeTextButton("Answer it instead", function () {
                state.followUpSkipped[index] = false;
                onChange();
            }));
            container.appendChild(skipped);
            return;
        }

        const options = document.createElement("div");
        options.className = "mt-4 space-y-3";
        followUp.options.forEach(function (option) {
            options.appendChild(ns.ui.createOptionLabel({
                name: "follow-up-answer",
                value: option,
                selected: state.followUpAnswers[index] === option,
                onSelect: function (value) {
                    state.followUpAnswers[index] = value;
                    onChange();
                }
            }));
        });
        container.appendChild(options);

        const skipWrapper = document.createElement("div");
        skipWrapper.className = "mt-3";
        skipWrapper.appendChild(makeTextButton("Skip this question", function () {
            state.followUpAnswers[index] = "";
            state.followUpSkipped[index] = true;
            onChange();
        }));
        container.appendChild(skipWrapper);
    }

    ns.followUp = { sync: sync, render: render };
})(window.SerenifyCheckIn = window.SerenifyCheckIn || {});
