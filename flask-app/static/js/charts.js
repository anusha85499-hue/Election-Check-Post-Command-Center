/* All six dashboard charts. Every number comes from /api/charts, which reads SQLite.
   A chart with nothing to show says "No data yet" instead of drawing an empty ring. */
(function () {
  "use strict";

  var canvases = {
    postStatus: document.getElementById("chartPostStatus"),
    daily: document.getElementById("chartDailyActivity"),
    deployment: document.getElementById("chartDeployment"),
    distribution: document.getElementById("chartDistribution"),
    reportStatus: document.getElementById("chartReportStatus"),
    weekly: document.getElementById("chartWeekly")
  };
  if (!window.Chart || !canvases.postStatus) return;

  function themeIsDark() {
    return document.documentElement.getAttribute("data-theme") !== "light";
  }

  function palette() {
    var dark = themeIsDark();
    return {
      dark: dark,
      royal: dark ? "#60a5fa" : "#1d4ed8",
      green: dark ? "#34d399" : "#16a34a",
      red: dark ? "#f87171" : "#dc2626",
      orange: dark ? "#fbbf24" : "#f59e0b",
      sky: dark ? "#38bdf8" : "#0ea5e9",
      purple: dark ? "#a78bfa" : "#7c3aed",
      grid: dark ? "#22304a" : "#eef2f8",
      ring: dark ? "#131c2e" : "#fff",
      text: dark ? "#9fb0cc" : "#5a6b84"
    };
  }

  var charts = {};

  function lineFill(ctx, colour) {
    var gradient = ctx.createLinearGradient(0, 0, 0, 260);
    gradient.addColorStop(0, colour + "55");
    gradient.addColorStop(1, colour + "05");
    return gradient;
  }

  function shortDate(value) {
    var parts = String(value).split("-");
    if (parts.length !== 3) return value;
    var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return parts[2].replace(/^0/, "") + " " + months[parseInt(parts[1], 10) - 1];
  }

  function anyValues(values) {
    return (values || []).some(function (value) { return Number(value) > 0; });
  }

  /* Show the "No data yet" card over a canvas with nothing to draw, and hide the
     canvas underneath so no empty grid or ring is painted. */
  function paint(canvas, hasData, build) {
    var box = document.getElementById(canvas.id + "-empty");
    if (!hasData) {
      if (box) box.style.display = "flex";
      canvas.style.visibility = "hidden";
      if (charts[canvas.id]) { charts[canvas.id].destroy(); delete charts[canvas.id]; }
      return;
    }
    if (box) box.style.display = "none";
    canvas.style.visibility = "visible";
    if (charts[canvas.id]) charts[canvas.id].destroy();
    charts[canvas.id] = build();
  }

  function draw(data) {
    var c = canvases;
    var colours = palette();
    Chart.defaults.font.family = '"Segoe UI", system-ui, sans-serif';
    Chart.defaults.color = colours.text;

    paint(c.postStatus, anyValues(data.post_status.data), function () {
      return new Chart(c.postStatus, {
        type: "doughnut",
        data: {
          labels: data.post_status.labels,
          datasets: [{
            data: data.post_status.data,
            backgroundColor: [colours.green, colours.red, colours.orange],
            borderWidth: 2, borderColor: colours.ring
          }]
        },
        options: {
          responsive: true, maintainAspectRatio: false, cutout: "62%",
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 12, padding: 14 } },
            tooltip: { callbacks: { label: function (ctx) { return " " + ctx.label + ": " + ctx.parsed + " posts"; } } }
          }
        }
      });
    });

    paint(c.daily, anyValues(data.daily_activity.data), function () {
      return new Chart(c.daily, {
        type: "bar",
        data: {
          labels: data.daily_activity.labels.map(shortDate),
          datasets: [{
            label: "Activity events", data: data.daily_activity.data,
            backgroundColor: colours.royal, borderRadius: 6, maxBarThickness: 26
          }]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: { legend: { display: true, position: "bottom", labels: { boxWidth: 12 } } },
          scales: {
            y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: colours.grid } },
            x: { grid: { display: false } }
          }
        }
      });
    });

    paint(c.deployment, anyValues(data.officer_deployment.data), function () {
      return new Chart(c.deployment, {
        type: "line",
        data: {
          labels: data.officer_deployment.labels.map(shortDate),
          datasets: [{
            label: "Officers deployed", data: data.officer_deployment.data,
            borderColor: colours.green, backgroundColor: lineFill(c.deployment.getContext("2d"), colours.green),
            fill: true, tension: .35, pointRadius: 2, borderWidth: 2
          }]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
          scales: {
            y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: colours.grid } },
            x: { grid: { display: false }, ticks: { maxTicksLimit: 8 } }
          }
        }
      });
    });

    paint(c.distribution, data.post_distribution.labels.length > 0 && anyValues(data.post_distribution.data), function () {
      return new Chart(c.distribution, {
        type: "bar",
        data: {
          labels: data.post_distribution.labels,
          datasets: [{
            label: "Check posts", data: data.post_distribution.data,
            backgroundColor: colours.sky, borderRadius: 6, maxBarThickness: 28
          }]
        },
        options: {
          responsive: true, maintainAspectRatio: false, indexAxis: "y",
          plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
          scales: {
            x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: colours.grid } },
            y: { grid: { display: false } }
          }
        }
      });
    });

    paint(c.reportStatus, anyValues(data.report_status.data), function () {
      return new Chart(c.reportStatus, {
        type: "doughnut",
        data: {
          labels: data.report_status.labels,
          datasets: [{
            data: data.report_status.data,
            backgroundColor: [colours.orange, colours.sky, colours.green],
            borderWidth: 2, borderColor: colours.ring
          }]
        },
        options: {
          responsive: true, maintainAspectRatio: false, cutout: "62%",
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 12, padding: 14 } },
            tooltip: { callbacks: { label: function (ctx) { return " " + ctx.label + ": " + ctx.parsed + " reports"; } } }
          }
        }
      });
    });

    paint(c.weekly, anyValues(data.weekly_trends.data), function () {
      return new Chart(c.weekly, {
        type: "line",
        data: {
          labels: data.weekly_trends.labels,
          datasets: [{
            label: "Monitoring activity", data: data.weekly_trends.data,
            borderColor: colours.purple, backgroundColor: lineFill(c.weekly.getContext("2d"), colours.purple),
            fill: true, tension: .35, pointRadius: 3, borderWidth: 2
          }]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
          scales: {
            y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: colours.grid } },
            x: { grid: { display: false } }
          }
        }
      });
    });
  }

  var currentDays = 14;

  function load(days) {
    currentDays = days;
    fetch("/api/charts?days=" + days, { headers: { "Accept": "application/json" } })
      .then(function (response) {
        if (!response.ok) throw new Error("Could not load chart data");
        return response.json();
      })
      .then(draw)
      .catch(function (error) {
        var box = document.getElementById("chartError");
        if (box) { box.textContent = error.message; box.classList.remove("d-none"); }
      });
  }

  var selector = document.getElementById("chartDays");
  var days = selector ? parseInt(selector.value, 10) : 14;
  load(days);

  /* redraw the charts in the new palette when the theme is switched */
  window.ECPCOnThemeChange = function () { load(currentDays); };

  if (selector) {
    selector.addEventListener("change", function () {
      load(parseInt(selector.value, 10));
    });
  }
})();
