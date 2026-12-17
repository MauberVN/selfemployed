/*
  Income by month (statistics page). Progressive enhancement: the same figures are always in the
  table next to the chart, so without this script (or without Chart.js) nothing is lost.
  Colours are read from the CSS variables of theme.css; there are no animations.
*/
(function () {
  "use strict";

  var canvas = document.getElementById("income-chart");
  var source = document.getElementById("stats-monthly");
  if (!canvas || !source || typeof Chart === "undefined") {
    return;
  }

  var data = JSON.parse(source.textContent);
  var root = getComputedStyle(document.documentElement);
  var primary = root.getPropertyValue("--se-primary").trim();
  var surface = root.getPropertyValue("--se-surface").trim();
  var gridColor = root.getPropertyValue("--se-border").trim();
  var muted = root.getPropertyValue("--se-text-muted").trim();

  var currency = canvas.dataset.currency || "";
  var ordersLabel = canvas.dataset.ordersLabel || "";
  var nbsp = "\u00a0";
  var withCents = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  var whole = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });

  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.font.size = 13;

  new Chart(canvas, {
    type: "line",
    data: {
      labels: data.labels,
      datasets: [
        {
          data: data.values,
          borderColor: primary,
          borderWidth: 2,
          tension: 0,
          fill: false,
          pointRadius: 4,
          pointHoverRadius: 6,
          pointBorderWidth: 2,
          pointBorderColor: primary,
          // months of the chosen period: filled points; the others: hollow (shape, not only colour)
          pointBackgroundColor: data.inPeriod.map(function (inside) {
            return inside ? primary : surface;
          })
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          displayColors: false,
          callbacks: {
            label: function (item) {
              return withCents.format(item.parsed.y) + nbsp + currency;
            },
            afterLabel: function (item) {
              return ordersLabel + ": " + data.counts[item.dataIndex];
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: muted, maxRotation: 0, autoSkip: true, autoSkipPadding: 12 }
        },
        y: {
          beginAtZero: true,
          grid: { color: gridColor },
          border: { display: false },
          ticks: {
            color: muted,
            callback: function (value) {
              return whole.format(value);
            }
          }
        }
      }
    }
  });
})();
