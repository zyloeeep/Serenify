/*
 * question_randomizer.js
 * Gets this check-in's five questions.
 *
 * The random selection and the repeat prevention (last 2 completed check-ins)
 * are done by the Django server and stored in the database, so they work
 * across devices and browsers. The same questions come back for the whole
 * active check-in, which is why Next/Previous never re-randomize anything.
 */
(function (ns) {
    "use strict";

    const LOAD_ERROR = "We couldn't load your check-in. Please refresh the page.";

    async function load(startUrl, csrfToken) {
        let response;
        try {
            response = await fetch(startUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "X-CSRFToken": csrfToken,
                    "Accept": "application/json"
                }
            });
        } catch (networkError) {
            throw new Error(LOAD_ERROR);
        }

        let data = null;
        try {
            data = await response.json();
        } catch (parseError) {
            data = null;
        }

        if (
            !response.ok ||
            !data ||
            !Array.isArray(data.questions) ||
            data.questions.length === 0
        ) {
            throw new Error((data && data.error) || LOAD_ERROR);
        }
        return data;
    }

    ns.randomizer = { load: load };
})(window.SerenifyCheckIn = window.SerenifyCheckIn || {});
