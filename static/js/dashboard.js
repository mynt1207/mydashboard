/* ── Chart.js global defaults ── */
Chart.defaults.color = "#7a8aaa";
Chart.defaults.font.family = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
Chart.defaults.font.size = 12;
Chart.register(ChartDataLabels);

const PALETTE = [
  "#4f7fff", "#f97316", "#22c55e", "#a855f7",
  "#06b6d4", "#eab308", "#ef4444", "#ec4899",
  "#84cc16", "#14b8a6",
];

let charts = {};

/* ── Helpers ── */
function fmt(n) {
  if (n === null || n === undefined) return "—";
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + "M";
  if (n >= 1_000)     return (n / 1_000).toFixed(1) + "K";
  return n.toLocaleString(undefined, { maximumFractionDigits: 0 });
}

function fmtFull(n) {
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function destroyChart(key) {
  if (charts[key]) { charts[key].destroy(); delete charts[key]; }
}

/* ── KPI cards ── */
function renderKPIs(s) {
  document.getElementById("total-revenue").textContent    = fmt(s.total_revenue);
  document.getElementById("total-orders").textContent     = s.total_orders.toLocaleString();
  document.getElementById("unique-customers").textContent = s.unique_customers.toLocaleString();
  document.getElementById("avg-order").textContent        = fmt(s.avg_order_value);
  document.getElementById("unique-products").textContent  = s.unique_products.toLocaleString();
  document.getElementById("unique-staff").textContent     = s.unique_staff.toLocaleString();
}

/* ── Monthly Trend (dual-axis: bar + line) ── */
function renderMonthly(trend) {
  destroyChart("monthly");
  const ctx = document.getElementById("monthlyChart").getContext("2d");

  const growthData = trend.mom_growth.map((v, i) => v === null ? null : { x: trend.labels[i], y: v });

  charts.monthly = new Chart(ctx, {
    data: {
      labels: trend.labels,
      datasets: [
        {
          type: "bar",
          label: "Revenue",
          data: trend.revenue,
          backgroundColor: "#4f7fff33",
          borderColor: "#4f7fff",
          borderWidth: 1.5,
          borderRadius: 5,
          yAxisID: "yRevenue",
          datalabels: { display: false },
        },
        {
          type: "line",
          label: "MoM Growth %",
          data: trend.mom_growth,
          borderColor: "#f97316",
          backgroundColor: "#f9731622",
          borderWidth: 2,
          pointRadius: 4,
          pointHoverRadius: 6,
          pointBackgroundColor: "#f97316",
          fill: false,
          tension: 0.35,
          yAxisID: "yGrowth",
          spanGaps: true,
          datalabels: {
            display: (ctx) => ctx.dataIndex > 0 && ctx.dataset.data[ctx.dataIndex] !== null,
            color: "#f97316",
            font: { size: 10, weight: "600" },
            formatter: (v) => v === null ? "" : v + "%",
            anchor: "end",
            align: "top",
          },
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label(ctx) {
              if (ctx.datasetIndex === 0) return `Revenue: ${fmtFull(ctx.raw)}`;
              return ctx.raw !== null ? `Growth: ${ctx.raw}%` : null;
            },
          },
        },
      },
      scales: {
        x: {
          grid: { color: "#2a314820" },
          ticks: { maxTicksLimit: 14 },
        },
        yRevenue: {
          type: "linear",
          position: "left",
          grid: { color: "#2a314840" },
          ticks: { callback: (v) => fmt(v) },
        },
        yGrowth: {
          type: "linear",
          position: "right",
          grid: { drawOnChartArea: false },
          ticks: { callback: (v) => v + "%" },
        },
      },
    },
  });
}

/* ── Horizontal bar chart (customers / products) ── */
function renderHorizontalBar(canvasId, labels, values, color, chartKey) {
  destroyChart(chartKey);
  const ctx = document.getElementById(canvasId).getContext("2d");
  const maxVal = Math.max(...values);

  charts[chartKey] = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [{
        data: values,
        backgroundColor: color + "33",
        borderColor: color,
        borderWidth: 1.5,
        borderRadius: 4,
        datalabels: {
          display: true,
          anchor: "end",
          align: "right",
          color: "#7a8aaa",
          font: { size: 11 },
          formatter: (v) => fmt(v),
        },
      }],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (c) => " " + fmtFull(c.raw) } },
      },
      scales: {
        x: {
          grid: { color: "#2a314840" },
          ticks: { callback: (v) => fmt(v) },
          max: maxVal * 1.18,
        },
        y: {
          grid: { display: false },
          ticks: {
            font: { size: 12 },
            callback(val) {
              const lbl = this.getLabelForValue(val);
              return lbl.length > 22 ? lbl.slice(0, 20) + "…" : lbl;
            },
          },
        },
      },
    },
  });
}

/* ── Donut chart (category) ── */
function renderDonut(items) {
  destroyChart("category");
  const el = document.getElementById("category-empty");

  if (!items || items.length === 0) {
    el.classList.remove("hidden");
    return;
  }
  el.classList.add("hidden");

  const ctx = document.getElementById("categoryChart").getContext("2d");
  charts.category = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: items.map((i) => i.name),
      datasets: [{
        data: items.map((i) => i.revenue),
        backgroundColor: PALETTE.map((c) => c + "cc"),
        borderColor: "#161b27",
        borderWidth: 2,
        hoverBorderWidth: 0,
        datalabels: {
          display: (ctx) => {
            const total = ctx.dataset.data.reduce((a, b) => a + b, 0);
            return ctx.dataset.data[ctx.dataIndex] / total > 0.03;
          },
          color: "#fff",
          font: { size: 11, weight: "700" },
          formatter: (v, ctx) => {
            const total = ctx.chart.data.datasets[0].data.reduce((a, b) => a + b, 0);
            return ((v / total) * 100).toFixed(1) + "%";
          },
        },
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "62%",
      plugins: {
        legend: {
          position: "right",
          labels: { boxWidth: 12, padding: 14, color: "#7a8aaa" },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const total = ctx.dataset.data.reduce((a, b) => a + b, 0);
              const pct = ((ctx.raw / total) * 100).toFixed(1);
              return ` ${fmtFull(ctx.raw)} (${pct}%)`;
            },
          },
        },
      },
    },
  });
}

/* ── Staff table ── */
function renderStaff(staffList) {
  const tbody = document.getElementById("staff-tbody");
  const totalRev = staffList.reduce((s, r) => s + r.revenue, 0);
  const maxRev   = staffList[0]?.revenue || 1;

  tbody.innerHTML = staffList.map((s, i) => {
    const rank  = i + 1;
    const cls   = rank <= 3 ? `rank-${rank}` : "rank-n";
    const share = totalRev > 0 ? ((s.revenue / totalRev) * 100).toFixed(1) : 0;
    const pct   = ((s.revenue / maxRev) * 100).toFixed(1);

    return `
      <tr>
        <td><span class="rank-badge ${cls}">${rank}</span></td>
        <td><strong>${esc(s.name)}</strong></td>
        <td>
          <div class="revenue-bar-wrap">
            <div class="revenue-bar-bg">
              <div class="revenue-bar-fill" style="width:${pct}%"></div>
            </div>
            <span style="white-space:nowrap;font-variant-numeric:tabular-nums;">${fmt(s.revenue)}</span>
          </div>
        </td>
        <td>${s.orders}</td>
        <td>${fmt(s.avg_order)}</td>
        <td style="color:var(--text-muted)">${share}%</td>
      </tr>`;
  }).join("");
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);
}

/* ── Main load ── */
async function loadDashboard() {
  document.getElementById("loading").classList.remove("hidden");
  document.getElementById("dashboard").classList.add("hidden");
  document.getElementById("error-state").classList.add("hidden");

  try {
    const res = await fetch("/api/dashboard");
    const json = await res.json();

    document.getElementById("loading").classList.add("hidden");

    if (json.status !== "ok") {
      showError(json.message || "Unknown error");
      return;
    }

    const d = json.data;

    renderKPIs(d.summary);
    renderMonthly(d.monthly_trend);
    renderHorizontalBar(
      "customersChart",
      d.top_customers.map((c) => c.name),
      d.top_customers.map((c) => c.revenue),
      "#4f7fff", "customers"
    );
    renderHorizontalBar(
      "productsChart",
      d.top_products.map((p) => p.name),
      d.top_products.map((p) => p.revenue),
      "#22c55e", "products"
    );
    renderStaff(d.top_staff);
    renderDonut(d.category_breakdown.length ? d.category_breakdown : d.restaurant_type_breakdown);

    document.getElementById("record-count").textContent =
      `${json.data.record_count.toLocaleString()} records processed`;
    document.getElementById("last-updated").textContent =
      "Updated " + new Date().toLocaleTimeString();

    if (d.errors && d.errors.length > 0) {
      console.warn("Sheet fetch errors:", d.errors);
    }

    document.getElementById("dashboard").classList.remove("hidden");

  } catch (err) {
    document.getElementById("loading").classList.add("hidden");
    showError(err.message);
  }
}

function showError(msg) {
  const el = document.getElementById("error-state");
  el.classList.remove("hidden");
  document.getElementById("error-title").textContent = "Could not load dashboard";
  document.getElementById("error-msg").textContent   = msg;
  if (msg.includes("service-account") || msg.includes("credentials") || msg.includes("not found")) {
    document.getElementById("setup-guide").classList.remove("hidden");
  }
}

/* ── Init ── */
loadDashboard();
