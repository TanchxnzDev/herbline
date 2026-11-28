// สคริปต์หลังบ้าน: กราฟ (Chart.js ในเครื่อง) + เลือกทั้งหมดในตาราง
(function () {
  var INK = "#2B313B", MUTED = "#8D9197", LINE = "#E4E8EF", GREEN = "#4B7130";

  function drawCharts(root) {
    if (!window.Chart) return;
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = MUTED;
    root.querySelectorAll("canvas[data-chart]:not([data-drawn])").forEach(function (canvas) {
      var src = document.getElementById(canvas.dataset.chart);
      if (!src) return;
      var data = JSON.parse(src.textContent);
      canvas.dataset.drawn = "1";
      new Chart(canvas, {
        type: "bar",
        data: {
          labels: data.labels,
          datasets: [{ label: "ยอดขาย (บาท)", data: data.revenue, backgroundColor: GREEN, borderRadius: 4, maxBarThickness: 28 }]
        },
        options: {
          maintainAspectRatio: false,
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { label: function (c) { return "฿" + c.parsed.y.toLocaleString("th-TH"); } } }
          },
          scales: {
            x: { grid: { display: false }, ticks: { color: MUTED } },
            y: { beginAtZero: true, grid: { color: LINE }, border: { display: false },
                 ticks: { color: MUTED, callback: function (v) { return "฿" + Number(v).toLocaleString("th-TH"); } } }
          }
        }
      });
    });
  }

  // กราฟจากคำตอบ AI: <figure><canvas data-ai-chart></canvas><script type="application/json">{spec}</script></figure>
  // สีหมวดหมู่ตามลำดับคงที่ (ผ่านตัวตรวจ CVD แล้ว): เขียวแบรนด์, เหลือง, น้ำเงิน, ส้ม / "อื่น ๆ" = เทา
  var SERIES = ["#4B7130", "#eda100", "#2a78d6", "#eb6834"], OTHER = "#8D9197";

  function drawAiCharts(root) {
    if (!window.Chart) return;
    root.querySelectorAll("canvas[data-ai-chart]:not([data-drawn])").forEach(function (canvas) {
      var src = canvas.closest("figure").querySelector('script[type="application/json"]');
      if (!src) return;
      var spec = JSON.parse(src.textContent);
      canvas.dataset.drawn = "1";
      var unit = spec.unit || "";
      var fmt = function (v) {
        var n = Number(v).toLocaleString("th-TH", { maximumFractionDigits: 2 });
        return unit === "บาท" ? "฿" + n : n + (unit ? " " + unit : "");
      };
      var isPie = spec.type === "doughnut";
      var datasets = spec.datasets.map(function (d, i) {
        var color = SERIES[i % SERIES.length];
        if (isPie) {
          return {
            label: d.label, data: d.data, borderColor: "#fff", borderWidth: 2,
            backgroundColor: spec.labels.map(function (l, j) { return l === "อื่น ๆ" ? OTHER : SERIES[j % SERIES.length]; })
          };
        }
        return spec.type === "line"
          ? { label: d.label, data: d.data, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 4, pointHoverRadius: 6, tension: 0 }
          : { label: d.label, data: d.data, backgroundColor: color, borderRadius: 4, maxBarThickness: 32, borderColor: "#fff", borderWidth: { left: 1, right: 1 } };
      });
      new Chart(canvas, {
        type: spec.type,
        data: { labels: spec.labels, datasets: datasets },
        options: {
          maintainAspectRatio: false,
          interaction: { mode: isPie ? "nearest" : "index", intersect: false },
          plugins: {
            // มี 2 ชุดขึ้นไปต้องมี legend (สีไม่ใช่ทางเดียวที่บอกว่าเป็นชุดไหน)
            legend: { display: isPie || datasets.length > 1, position: "bottom", labels: { boxWidth: 12, color: INK } },
            tooltip: { callbacks: { label: function (c) { return (c.dataset.label ? c.dataset.label + ": " : "") + fmt(c.parsed.y !== undefined ? c.parsed.y : c.parsed); } } }
          },
          scales: isPie ? {} : {
            x: { grid: { display: false }, ticks: { color: MUTED, maxRotation: 0, autoSkip: true } },
            y: { beginAtZero: true, grid: { color: LINE }, border: { display: false }, ticks: { color: MUTED, callback: fmt } }
          }
        }
      });
    });
  }
  document.addEventListener("DOMContentLoaded", function () { drawAiCharts(document); });
  document.addEventListener("htmx:afterSettle", function (e) { drawAiCharts(document); });

  // ช่อง "เลือกทั้งหมด" ในตาราง: <input class="js-check-all" data-target=".row-check">
  document.addEventListener("change", function (e) {
    if (e.target.classList.contains("js-check-all")) {
      document.querySelectorAll(e.target.dataset.target).forEach(function (cb) { cb.checked = e.target.checked; });
    }
  });

  // ปุ่มที่ต้องยืนยันก่อน: <button data-confirm="ข้อความ">
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-confirm]");
    if (btn && !window.confirm(btn.dataset.confirm)) e.preventDefault();
  });

  document.addEventListener("DOMContentLoaded", function () { drawCharts(document); });
  document.addEventListener("htmx:afterSettle", function (e) { drawCharts(e.target); });
})();
