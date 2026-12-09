/*
 * student_check_in.js
 * Main controller: loads the questions, renders them and wires everything.
 * Needs (loaded before it): check_in_validation.js, check_in_ui.js,
 * question_randomizer.js, follow_up_questions.js, check_in_navigation.js
 */
document.addEventListener("DOMContentLoaded", function () {
    "use strict";

    const ns = window.SerenifyCheckIn;
    const root = document.getElementById("questionnaire");

    // Guard: never initialize twice (avoids duplicate event listeners).
    if (!ns || !root || root.dataset.initialized === "true") {
        return;
    }
    root.dataset.initialized = "true";

    const DEFAULT_ERROR = "Please select an answer before continuing.";

    const els = {
        questionTitle: document.getElementById("question-title"),
        questionDescription: document.getElementById("question-description"),
        answerOptions: document.getElementById("answer-options"),
        followUpContainer: document.getElementById("follow-up-container"),
        questionCount: document.getElementById("question-count"),
        progressBar: document.getElementById("progress-bar"),
        backButton: document.getElementById("back-button"),
        nextButton: document.getElementById("next-button"),
        errorMessage: document.getElementById("error-message"),
        complete: document.getElementById("check-in-complete"),
        supportBox: document.getElementById("support-message"),
        supportHeading: document.getElementById("support-message-heading"),
        supportText: document.getElementById("support-message-text"),
        supportNote: document.getElementById("support-message-note")
    };

    // Shows the personalized message returned by the server (textContent only).
    function showSupportMessage(message) {
        if (!els.supportBox || !message || !message.text) {
            return;
        }
        if (message.heading) {
            els.supportHeading.textContent = message.heading;
        }
        els.supportText.textContent = message.text;
        els.supportNote.textContent = message.note || "";
        els.supportBox.classList.remove("hidden");
    }

    const csrfInput = root.querySelector("[name=csrfmiddlewaretoken]");
    const csrfToken = csrfInput ? csrfInput.value : "";

    const state = {
        checkinId: null,
        questions: [],
        current: 0,
        answers: [],
        followUpAnswers: [],
        followUpSkipped: [],
        busy: true,        // true while loading/submitting
        completed: false
    };

    function showError(message) {
        els.errorMessage.textContent = message || DEFAULT_ERROR;
        els.errorMessage.classList.remove("hidden");
    }

    function hideError() {
        els.errorMessage.classList.add("hidden");
    }

    function renderQuestion() {
        const index = state.current;
        const question = state.questions[index];

        els.questionTitle.textContent = (index + 1) + ". " + question.title;
        els.questionDescription.textContent = question.description || "";

        els.answerOptions.innerHTML = "";
        question.options.forEach(function (option) {
            els.answerOptions.appendChild(ns.ui.createOptionLabel({
                name: "answer",
                value: option,
                selected: state.answers[index] === option,
                onSelect: function (value) {
                    state.answers[index] = value;
                    ns.followUp.sync(state);   // clear a follow-up that no longer applies
                    hideError();
                    renderQuestion();
                }
            }));
        });

        ns.followUp.render(els.followUpContainer, state, renderQuestion);
        ns.navigation.update(state, els);
    }

    async function submit() {
        if (!ns.validation.allAnswered(state)) {
            showError("Please answer every question before submitting.");
            return;
        }

        state.busy = true;
        ns.navigation.update(state, els);

        try {
            const response = await fetch(root.dataset.submitUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfToken,
                    "Accept": "application/json"
                },
                body: JSON.stringify(ns.validation.buildSubmission(state))
            });

            let data = null;
            try {
                data = await response.json();
            } catch (parseError) {
                data = null;
            }

            if (!response.ok) {
                throw new Error((data && data.error) || "Something went wrong. Please try again.");
            }

            state.completed = true;
            // Go straight to the "Your Check-in Results" page.
            if (data && data.redirect_url) {
                window.location.assign(data.redirect_url);
                return;
            }
            showSupportMessage(data && data.message);
            root.classList.add("hidden");
            if (els.complete) {
                els.complete.classList.remove("hidden");
            }
        } catch (error) {
            showError(error.message || "Something went wrong. Please try again.");
        } finally {
            if (!state.completed) {
                state.busy = false;
                ns.navigation.update(state, els);
            }
        }
    }

    els.nextButton.addEventListener("click", function () {
        if (state.busy) {
            return;
        }
        const result = ns.navigation.next(state);
        if (result === "blocked") {
            showError(DEFAULT_ERROR);
        } else if (result === "moved") {
            hideError();
            renderQuestion();
        } else {
            hideError();
            submit();
        }
    });

    els.backButton.addEventListener("click", function () {
        if (state.busy) {
            return;
        }
        if (ns.navigation.back(state)) {
            hideError();
            renderQuestion();
        }
    });

    // ----- Start: get the five questions for this check-in -----
    els.questionTitle.textContent = "Loading your questions…";
    els.backButton.disabled = true;
    els.nextButton.disabled = true;

    ns.randomizer.load(root.dataset.startUrl, csrfToken)
        .then(function (data) {
            state.checkinId = data.checkin_id;
            state.questions = data.questions;
            state.answers = new Array(data.questions.length).fill("");
            state.followUpAnswers = new Array(data.questions.length).fill("");
            state.followUpSkipped = new Array(data.questions.length).fill(false);
            state.busy = false;
            renderQuestion();
        })
        .catch(function (error) {
            els.questionTitle.textContent = "";
            showError(error.message);
        });
});
