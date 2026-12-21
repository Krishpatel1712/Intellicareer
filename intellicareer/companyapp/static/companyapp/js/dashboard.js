/* ==========================================================================
   IntelliCareer CompanyApp — Dashboard & Reports Chart.js Initializer
   Reads chart payloads safely from <script type="application/json" id="coChartData">
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
  const dataEl = document.getElementById("coChartData");
  if (!dataEl) return;

  let payload = {};
  try {
    payload = JSON.parse(dataEl.textContent || "{}");
  } catch (err) {
    console.error("IntelliCareer: Failed to parse chart data JSON.", err);
    return;
  }

  const showFallback = (canvasId, msg) => {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !canvas.parentElement) return;
    canvas.parentElement.innerHTML = `<div class="co-chart-fallback">${msg}</div>`;
  };

  if (typeof Chart === "undefined") {
    ["statusChart", "monthlyChart", "jobWiseChart", "trendChart"].forEach((id) => {
      showFallback(id, "Chart library unavailable offline. Check your internet connection to view interactive charts.");
    });
    return;
  }

  // 1. Application Status Doughnut Chart (Dashboard)
  const statusCanvas = document.getElementById("statusChart");
  if (statusCanvas && Array.isArray(payload.statusLabels)) {
    const total = (payload.statusValues || []).reduce((acc, v) => acc + Number(v || 0), 0);
    if (total === 0) {
      showFallback("statusChart", "No applications yet — status breakdown will appear here automatically.");
    } else {
      new Chart(statusCanvas, {
        type: "doughnut",
        data: {
          labels: payload.statusLabels,
          datasets: [{
            data: payload.statusValues,
            backgroundColor: ["#f59e0b", "#3b82f6", "#7c3aed", "#0ea5e9", "#10b981", "#ef4444"],
            borderWidth: 2,
            borderColor: "#ffffff",
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "62%",
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 12, padding: 14 } },
          },
        },
      });
    }
  }

  // 2. Monthly Applications Bar Chart (Dashboard)
  const monthlyCanvas = document.getElementById("monthlyChart");
  if (monthlyCanvas && Array.isArray(payload.monthlyLabels)) {
    new Chart(monthlyCanvas, {
      type: "bar",
      data: {
        labels: payload.monthlyLabels,
        datasets: [{
          label: "Applications",
          data: payload.monthlyValues || [],
          backgroundColor: "#2563eb",
          borderRadius: 8,
          maxBarThickness: 46,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  // 3. Job-Wise Applications Horizontal Bar Chart (Reports)
  const jobWiseCanvas = document.getElementById("jobWiseChart");
  if (jobWiseCanvas && Array.isArray(payload.jobLabels)) {
    if (payload.jobLabels.length === 0) {
      showFallback("jobWiseChart", "Post jobs or internships to see job-wise application analytics.");
    } else {
      new Chart(jobWiseCanvas, {
        type: "bar",
        data: {
          labels: payload.jobLabels,
          datasets: [{
            label: "Applicants",
            data: payload.jobValues || [],
            backgroundColor: "#7c3aed",
            borderRadius: 6,
            maxBarThickness: 28,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          indexAxis: "y",
          plugins: { legend: { display: false } },
          scales: { x: { beginAtZero: true, ticks: { precision: 0 } } },
        },
      });
    }
  }

  // 4. Monthly Application Trends Area Line Chart (Reports)
  const trendCanvas = document.getElementById("trendChart");
  if (trendCanvas && Array.isArray(payload.monthlyLabels)) {
    new Chart(trendCanvas, {
      type: "line",
      data: {
        labels: payload.monthlyLabels,
        datasets: [{
          label: "Applications",
          data: payload.monthlyValues || [],
          borderColor: "#2563eb",
          backgroundColor: "rgba(37, 99, 235, 0.14)",
          fill: true,
          tension: 0.35,
          pointRadius: 4,
          pointBackgroundColor: "#2563eb",
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }
});
