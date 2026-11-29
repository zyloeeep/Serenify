/*
 * check_in_validation.js
 * Answer validation and submission preparation (no DOM access).
 * Final validation always happens again on the server.
 */
(function (ns) {
    "use strict";

    function isFollowUpTriggered(question, answer) {
        return Boolean(
            question &&
            question.follow_up &&
            answer &&
            question.follow_up.trigger_answers.indexOf(answer) !== -1
        );
    }

    function hasMainAnswer(state) {
        return Boolean(state.answers[state.current]);
    }

    function allAnswered(state) {
        return (
            state.questions.length > 0 &&
            state.questions.every(function (question, index) {
                return Boolean(state.answers[index]);
            })
        );
    }

    function buildSubmission(state) {
        return {
            checkin_id: state.checkinId,
            answers: state.questions.map(function (question, index) {
                const answer = state.answers[index];
                return {
                    question_id: question.id,
                    answer: answer,
                    follow_up_answer: isFollowUpTriggered(question, answer)
                        ? (state.followUpAnswers[index] || "")
                        : ""
                };
            })
        };
    }

    ns.validation = {
        isFollowUpTriggered: isFollowUpTriggered,
        hasMainAnswer: hasMainAnswer,
        allAnswered: allAnswered,
        buildSubmission: buildSubmission
    };
})(window.SerenifyCheckIn = window.SerenifyCheckIn || {});
