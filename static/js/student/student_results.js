// Draws the line, bar and radar charts on the counselor's student results page.
// Data comes from the permission-protected JSON endpoint named in data-url.
(function () {
  var root = document.getElementById("results-charts");
  var select = document.getElementById("checkin-select");
  var status = document.getElementById("chart-status");
  if (!root) return;
  if (typeof Chart === "undefined") {
    if (status) status.textContent = "Charts could not be loaded.";
    return;
  }

  var NAVY = "#1f1f5c";
  var LILAC = "#9797cd";
  var charts = {};

  function draw(key, canvasId, config) {
    if (charts[key]) charts[key].destroy();
    charts[key] = new Chart(document.getElementById(canvasId), config);
  }

  function scale(data) {
    return { min: data.scale.min, max: data.scale.max, ticks: { stepSize: 1 },
             title: { display: true, text: "Score (1–5, higher = more positive)" } };
  }

  function render(data) {
    // A) Overall trend. null values leave gaps (spanGaps: false).
    draw("trend", "trend-chart", {
      type: "line",
      data: {
        labels: data.trend.labels,
        datasets: [{
          label: "Overall wellbeing",
          data: data.trend.values,
          borderColor: NAVY, backgroundColor: LILAC,
          pointRadius: 5, tension: 0.2, spanGaps: false,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: { y: scale(data), x: { title: { display: true, text: "Check-in date" } } },
        plugins: {
          tooltip: { callbacks: { title: function (items) {
            return data.trend.titles[items[0].dataIndex];
          } } },
        },
      },
    });

    var sel = data.selected;
    if (!sel) {
      if (charts.bar) charts.bar.destroy();
      if (charts.radar) charts.radar.destroy();
      return;
    }
    if (select) select.value = String(sel.id);

    // B) Category bar chart. All 7 labels stay; a missing category has no bar.
    draw("bar", "bar-chart", {
      type: "bar",
      data: {
        labels: sel.bar.labels,
        datasets: [{ label: "Category score", data: sel.bar.values, backgroundColor: LILAC, borderColor: NAVY, borderWidth: 1 }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: { y: scale(data) },
        plugins: { legend: { display: false } },
      },
    });

    // C) Radar. Only categories that have an actual score are drawn.
    draw("radar", "radar-chart", {
      type: "radar",
      data: {
        labels: sel.radar.labels,
        datasets: [{ label: "Category score", data: sel.radar.values,
                     borderColor: NAVY, backgroundColor: "rgba(151,151,205,0.35)", pointBackgroundColor: NAVY }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: { r: { min: data.scale.min, max: data.scale.max, ticks: { stepSize: 1 } } },
        plugins: { legend: { display: false } },
      },
    });

    if (status) {
      var missing = sel.bar.values.filter(function (v) { return v === null; }).length;
      status.textContent = missing
        ? missing + " categor" + (missing === 1 ? "y was" : "ies were") + " not asked in this check-in."
        : "";
    }
  }

  function load(checkinId) {
    var url = root.dataset.url + (checkinId ? "?checkin=" + encodeURIComponent(checkinId) : "");
    if (status) status.textContent = "Loading…";
    fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (data) { if (status) status.textContent = ""; render(data); })
      .catch(function () { if (status) status.textContent = "Could not load chart data."; });
  }

  if (select) select.addEventListener("change", function () { load(select.value); });
  load(null);
})();