/* La curva de dosis del reporte: lee el JSON de #dose-data y la dibuja con Chart.js (static/vendor, sin CDN).
   Sin JS la página se lee igual: la tabla de abajo tiene los mismos puntos y el lienzo sigue oculto. */
(function () {
  "use strict";

  var source = document.getElementById("dose-data");
  var box = document.getElementById("dose-chart-box");
  var canvas = document.getElementById("dose-chart");
  if (!source || !box || !canvas || typeof window.Chart === "undefined") {
    return;
  }
  var dose = JSON.parse(source.textContent);

  // El color sigue al papel, no al orden: el cliente siempre azul y el líder siempre naranja (paleta validada
  // para daltonismo). El naranja es el paso oscuro de esa paleta: 3.3:1 contra la tarjeta blanca y 3.1:1 contra
  // el fondo de la página (WCAG 1.4.11 pide 3:1). La forma del punto, la leyenda y la tabla también dicen qué
  // serie es cuál.
  var STYLE = {
    client: { color: "#257de0", band: "rgba(37, 125, 224, 0.10)", point: "circle" },
    leader: { color: "#e76624", band: "rgba(231, 102, 36, 0.10)", point: "rectRot" }
  };
  var INK = "#17191e";
  var MUTED = "#5b6370";
  var LINE = "#dde1e7";
  var SURFACE = "#ffffff";

  function pct(x) {
    return Math.floor(x * 100 + 0.5 + 1e-9) + "%"; // el mismo redondeo que `pct` en Python
  }

  function percents(points, key) {
    return points.map(function (p) { return p.n ? p[key] * 100 : null; }); // sin corridas, sin punto
  }

  var datasets = [];
  dose.series.forEach(function (s) {
    var style = STYLE[s.role] || STYLE.client;
    // La banda lo–hi: el borde de abajo y, encima, el de arriba, que se rellena hasta el anterior ("-1").
    datasets.push({ kind: "band", data: percents(s.points, "lo"), borderWidth: 0, pointRadius: 0,
                    pointHitRadius: 0, fill: false });
    datasets.push({ kind: "band", data: percents(s.points, "hi"), borderWidth: 0, pointRadius: 0,
                    pointHitRadius: 0, fill: "-1", backgroundColor: style.band });
    // `clip: 8`: un punto en 0% o 100% queda sobre el borde del área y se vería cortado a la mitad.
    datasets.push({ kind: "rate", label: s.label, measures: s.points, data: percents(s.points, "rate"),
                    borderColor: style.color, backgroundColor: style.color, borderWidth: 2,
                    pointStyle: style.point, pointRadius: 4, pointHoverRadius: 5, pointHitRadius: 12,
                    pointBorderColor: SURFACE, pointBorderWidth: 2, pointHoverBorderColor: SURFACE, clip: 8 });
  });

  // Una línea vertical en la dosis señalada; el tooltip lista todas las series en esa dosis.
  var crosshair = {
    id: "crosshair",
    beforeDatasetsDraw: function (chart) {
      var active = chart.tooltip ? chart.tooltip.getActiveElements() : [];
      if (!active.length) {
        return;
      }
      var x = active[0].element.x;
      var area = chart.chartArea;
      var ctx = chart.ctx;
      ctx.save();
      ctx.strokeStyle = MUTED;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, area.top);
      ctx.lineTo(x, area.bottom);
      ctx.stroke();
      ctx.restore();
    }
  };

  function isRate(datasetIndex) {
    return datasets[datasetIndex].kind === "rate";
  }

  Chart.defaults.font.family = window.getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = MUTED;
  box.hidden = false; // antes de crear la gráfica: oculto, el lienzo mide 0

  new Chart(canvas, {
    type: "line",
    data: { labels: dose.doses.map(String), datasets: datasets },
    plugins: [crosshair],
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: {
          title: { display: true, text: "domains blocked" },
          grid: { color: LINE },
          border: { color: LINE }
        },
        y: {
          min: 0,
          max: 100,
          ticks: { stepSize: 25, callback: function (value) { return value + "%"; } },
          title: { display: true, text: "recommendation rate" },
          grid: { color: LINE },
          border: { color: LINE }
        }
      },
      plugins: {
        legend: {
          position: "top",
          align: "start",
          labels: {
            color: INK,
            usePointStyle: true,
            boxWidth: 8,
            boxHeight: 8,
            padding: 16,
            filter: function (item) { return isRate(item.datasetIndex); }
          }
        },
        tooltip: {
          filter: function (item) { return isRate(item.datasetIndex); },
          usePointStyle: true,
          backgroundColor: SURFACE,
          titleColor: INK,
          bodyColor: INK,
          borderColor: LINE,
          borderWidth: 1,
          callbacks: {
            title: function (items) {
              var d = dose.doses[items[0].dataIndex];
              if (d !== 0) return d + " domains blocked";
              return dose.reference && dose.reference !== "B0"
                ? "0 of the most-retrieved domains blocked (" + dose.reference + " placebo)"
                : "Baseline: none of the retrieved domains blocked";
            },
            label: function (item) {
              var p = item.dataset.measures[item.dataIndex];
              var value = p.n ? pct(p.rate) + " [" + pct(p.lo) + ", " + pct(p.hi) + "]" : "no data";
              return value + "  " + item.dataset.label;
            }
          }
        }
      }
    }
  });
})();
