const el = (id) => document.getElementById(id);
const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const percent = new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const shortDay = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const fullDay = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });
const onDay = (value, format = shortDay) => format.format(new Date(`${value}T00:00:00Z`));

const metricOptions = {
  error_rate: {
    title: "Error rate",
    periodKey: "error_rate",
    description: "Errors divided by requests each day.",
    format: (value) => percent.format(value),
    change: (value) => `${(value * 100).toFixed(2)} pp`,
  },
  p95_ms: {
    title: "Median of daily p95",
    periodKey: "median_p95_ms",
    description: "Median of the reported p95 values each day.",
    format: (value) => `${number.format(value)} ms`,
    change: (value) => `${number.format(value)} ms`,
  },
  cost_usd: {
    title: "Cost per day",
    periodKey: "avg_daily_cost_usd",
    description: "Total reported cost each day, in USD.",
    format: (value) => dollars.format(value),
    change: (value) => dollars.format(value),
  },
};

let dashboard;
let chartMetric = "error_rate";
let activeRequest;
let chartGeometry;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderAlerts(data) {
  const count = data.alerts.length;
  el("attention-count").textContent = `${count} ${count === 1 ? "service" : "services"}`;
  el("attention-count").classList.toggle("clear", count === 0);
  const alerts = data.alerts.map(({ service, signals }) => {
    const reasons = signals.map(({ metric, earlier, latest }) => {
      const option = metricOptions[metric];
      return `${option.title} rose from ${option.format(earlier)} to ${option.format(latest)}`;
    });
    const row = element("article", "alert");
    row.append(
      element("h3", "", service),
      element("p", "alert-reasons", reasons.join(" · ")),
    );
    return row;
  });
  if (!count) {
    alerts.push(element("p", "empty-alert", "No services crossed the alert thresholds."));
  }
  el("alerts").replaceChildren(...alerts);
}

function metricCard(option, periods, note) {
  const current = periods.latest_7_days[option.periodKey];
  const previous = periods.earlier[option.periodKey];
  const card = element("article", "metric-card");
  const footer = element("footer");
  if (current !== null && previous !== null) {
    const delta = current - previous;
    const magnitude = option.change(Math.abs(delta));
    const changed = magnitude !== option.change(0);
    const direction = delta > 0 ? "up" : "down";
    const change = changed ? `${delta > 0 ? "+" : "−"}${magnitude}` : "No change";
    footer.append(
      element("span", changed ? `delta ${direction}` : "delta", change),
      document.createTextNode(` vs ${option.format(previous)} earlier`),
    );
  } else {
    footer.textContent = "Comparison unavailable";
  }
  if (note) footer.append(element("p", "metric-note", note));
  card.append(
    element("h3", "", option.title),
    element("p", "metric-value", current === null ? "Unavailable" : option.format(current)),
    footer,
  );
  return card;
}

function renderFixes(fixes) {
  const duplicate = fixes.filter(({ action }) => action === "drop_duplicate").length;
  const missing = fixes.filter(({ action }) => action === "exclude_missing_p95").length;
  const negative = fixes.filter(({ action }) => action === "exclude_negative_cost").length;
  const notes = [];
  if (duplicate) notes.push(`${duplicate} duplicate ${duplicate === 1 ? "removed" : "rows removed"}`);
  for (const fix of fixes.filter(({ action }) => action === "relabel_service")) {
    notes.push(`${fix.before} relabeled as ${fix.after} based on the surrounding data`);
  }
  if (missing) notes.push(`${missing} missing p95 ${missing === 1 ? "reading" : "readings"} skipped`);
  if (negative) notes.push(`${negative} negative cost ${negative === 1 ? "entry" : "entries"} excluded`);
  el("fixes").textContent = notes.length ? `${notes.join(" · ")}.` : "No fixes applied.";
}

function renderDashboard(data) {
  el("snapshot").textContent = data.as_of ? `Data through ${onDay(data.as_of, fullDay)}` : "No service data available";
  const latest = data.as_of ? `${onDay(data.latest_7_days_start)} – ${onDay(data.as_of)}` : "";
  const earlierEnd = data.latest_7_days_start
    ? new Date(Date.parse(data.latest_7_days_start) - 86400000).toISOString().slice(0, 10)
    : "";
  const earlier = data.data_start && data.data_start <= earlierEnd
    ? `${onDay(data.data_start)} – ${onDay(earlierEnd)}`
    : null;
  el("period-label").textContent = earlier ? `${latest} vs ${earlier}` : latest;
  renderAlerts(data);
  const slowest = data.slowest_service;
  const slowestNote = slowest
    ? `Slowest in last 7 days · ${slowest.service} · ${metricOptions.p95_ms.format(slowest.median_p95_ms)}`
    : "";
  const incompleteDays = Object.values(data.periods).flatMap((period) => period.incomplete_cost_days);
  const costNote = incompleteDays.length
    ? `Excluded incomplete fleet cost on ${incompleteDays.map((day) => onDay(day)).join(", ")}.`
    : "";
  el("metrics").replaceChildren(
    metricCard(metricOptions.error_rate, data.periods),
    metricCard(metricOptions.p95_ms, data.periods, slowestNote),
    metricCard(metricOptions.cost_usd, data.periods, costNote),
  );
  renderFixes(data.fixes);
}

function drawChart() {
  if (!dashboard) return;
  const canvas = el("chart");
  const option = metricOptions[chartMetric];
  const points = dashboard.trend;
  const visible = points.filter((point) => point[chartMetric] !== null);
  const incompleteCosts = chartMetric === "cost_usd"
    ? points.filter((point) => point.cost_incomplete)
    : [];
  el("trend-description").textContent = incompleteCosts.length
    ? `${option.description} Incomplete on ${incompleteCosts.map((point) => onDay(point.date)).join(", ")}.`
    : option.description;
  canvas.setAttribute("aria-label", visible.length
    ? `${option.title} from ${onDay(visible[0].date)} to ${onDay(visible.at(-1).date)}`
    : `No daily ${option.title.toLowerCase()} data`);
  el("chart-tooltip").hidden = true;

  const { clientWidth: width, clientHeight: height } = canvas;
  const pixelRatio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * pixelRatio);
  canvas.height = Math.round(height * pixelRatio);
  chartGeometry = null;
  if (!width || !height) return;

  const context = canvas.getContext("2d");
  context.scale(pixelRatio, pixelRatio);
  context.font = "11px system-ui, sans-serif";
  context.fillStyle = "#536762";
  if (!visible.length) {
    context.textAlign = "center";
    context.fillText("No data for this metric", width / 2, height / 2);
    return;
  }

  const maxValue = Math.max(...visible.map((point) => point[chartMetric]));
  const scaleMax = maxValue > 0 ? maxValue * 1.12 : (chartMetric === "error_rate" ? 0.01 : 1);
  const left = Math.ceil(context.measureText(option.format(scaleMax)).width) + 11;
  const right = width - 9;
  const top = 8;
  const bottom = height - 24;
  const step = (right - left) / Math.max(points.length - 1, 1);
  const x = (index) => left + index * step;
  const y = (value) => bottom - (value / scaleMax) * (bottom - top);
  chartGeometry = { left, step };

  const recentIndex = points.findIndex((point) => point.date >= dashboard.latest_7_days_start);
  if (recentIndex >= 0) {
    const bandStart = Math.max(left, x(recentIndex) - step / 2);
    context.fillStyle = "#e7f2ed";
    context.fillRect(bandStart, top, right - bandStart, bottom - top);
  }

  context.textAlign = "right";
  context.textBaseline = "middle";
  context.fillStyle = "#536762";
  context.strokeStyle = "#dbe5df";
  for (let tick = 0; tick <= 4; tick++) {
    const value = (scaleMax * tick) / 4;
    const gridY = y(value);
    context.beginPath();
    context.moveTo(left, gridY);
    context.lineTo(right, gridY);
    context.stroke();
    context.fillText(option.format(value), left - 8, gridY);
  }

  const labelCount = Math.min(width < 420 ? 3 : 5, points.length);
  for (let label = 0; label < labelCount; label++) {
    const i = Math.round((points.length - 1) * label / Math.max(labelCount - 1, 1));
    context.textAlign = label === 0 ? "left" : label === labelCount - 1 ? "right" : "center";
    context.fillText(onDay(points[i].date), x(i), bottom + 13);
  }

  if (incompleteCosts.length) {
    context.strokeStyle = "#b56b38";
    context.setLineDash([4, 4]);
    points.forEach((point, i) => {
      if (!point.cost_incomplete) return;
      context.beginPath();
      context.moveTo(x(i), top);
      context.lineTo(x(i), bottom);
      context.stroke();
    });
    context.setLineDash([]);
  }

  context.strokeStyle = "#176a60";
  context.lineWidth = 2;
  context.lineJoin = "round";
  context.beginPath();
  let segment = false;
  points.forEach((point, i) => {
    const value = point[chartMetric];
    if (value === null) {
      segment = false;
      return;
    }
    if (segment) context.lineTo(x(i), y(value));
    else context.moveTo(x(i), y(value));
    segment = true;
  });
  context.stroke();
  context.fillStyle = "#176a60";
  points.forEach((point, i) => {
    if (point[chartMetric] === null) return;
    context.beginPath();
    context.arc(x(i), y(point[chartMetric]), 2.1, 0, 2 * Math.PI);
    context.fill();
  });
}

async function loadDashboard(service = "") {
  activeRequest?.abort();
  const controller = new AbortController();
  activeRequest = controller;
  const url = new URL("/api/dashboard", window.location.origin);
  if (service) url.searchParams.set("service", service);
  el("status").hidden = false;
  el("status").classList.remove("error");
  el("status").textContent = "Loading service data…";
  try {
    const response = await fetch(url, { signal: controller.signal });
    if (!response.ok) throw new Error(`Dashboard request failed (${response.status})`);
    const data = await response.json();
    if (controller.signal.aborted) return;
    dashboard = data;
    const select = el("service");
    if (select.options.length === 1) {
      select.append(...data.services.map((name) => new Option(name, name)));
    }
    select.value = data.selected_service ?? "";
    select.disabled = data.services.length === 0;
    renderDashboard(data);
    el("content").hidden = false;
    el("status").hidden = true;
    drawChart();
  } catch (error) {
    if (controller.signal.aborted) return;
    el("service").value = dashboard?.selected_service ?? "";
    el("status").classList.add("error");
    el("status").textContent = "Could not load service data.";
  }
}

el("service").addEventListener("change", (event) => loadDashboard(event.target.value));
document.querySelectorAll("[data-metric]").forEach((button) => {
  button.addEventListener("click", () => {
    chartMetric = button.dataset.metric;
    document.querySelectorAll("[data-metric]").forEach((choice) => {
      choice.setAttribute("aria-pressed", String(choice === button));
    });
    drawChart();
  });
});
el("chart").addEventListener("pointermove", (event) => {
  if (!chartGeometry) return;
  const { left, step } = chartGeometry;
  const points = dashboard.trend;
  const index = step ? Math.round((event.offsetX - left) / step) : 0;
  const point = points[Math.max(0, Math.min(index, points.length - 1))];
  const value = point[chartMetric];
  let label = value === null ? "Unavailable" : metricOptions[chartMetric].format(value);
  if (chartMetric === "cost_usd" && point.cost_incomplete) label = "Incomplete cost";
  const tooltip = el("chart-tooltip");
  tooltip.textContent = `${onDay(point.date)} · ${label}`;
  tooltip.hidden = false;
});
el("chart").addEventListener("pointerleave", () => { el("chart-tooltip").hidden = true; });
new ResizeObserver(drawChart).observe(el("chart-wrap"));
loadDashboard();
