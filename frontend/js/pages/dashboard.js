// Part 4: Futuristic Overview Dashboard
import { api, escapeHtml, formatDateTime } from "../api.js";
import { drawBarChart, drawDoughnutChart, drawLineChart, drawMultiBarChart } from "../charts.js";
import { ICONS } from "../icons.js";

export async function renderDashboard(container, navigate) {
  container.innerHTML = `<div class="loading-center"><span class="spinner"></span><span>Loading biometric telemetry &amp; matrix dimensions...</span></div>`;
  const data = await api("/api/dashboard");
  const s = data.summary;
  const ec = data.enrollment_counts || {};
  const sh = data.system_health;

  container.innerHTML = `
    <div class="welcome-banner">
      <div>
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;flex-wrap:wrap;">
          <span class="badge badge-cyan">SYSTEM ONLINE</span>
          <span class="badge badge-success">${ec.Enrolled || 0} Enrolled</span>
          ${(ec["Enrollment Pending"] || 0) > 0 ? `<span class="badge badge-warning">${ec["Enrollment Pending"]} Pending Review</span>` : ""}
          ${(ec["Re-enrollment Required"] || 0) > 0 ? `<span class="badge badge-danger">${ec["Re-enrollment Required"]} Re-enroll</span>` : ""}
          ${(ec["Not Enrolled"] || 0) > 0 ? `<span class="badge badge-blue">${ec["Not Enrolled"]} Not Enrolled</span>` : ""}
        </div>
        <h1>Welcome to <span class="grad-text">FACE MATRIX</span></h1>
        <p>Your intelligent campus attendance control center.</p>
      </div>
      <div class="toolbar-group">
        <button class="btn" data-nav="enrollment">${ICONS.enroll} Add Student Account</button>
        <button class="btn btn-primary" data-nav="recognition">${ICONS.scan} Launch Recognition</button>
      </div>
    </div>

    <div class="grid grid-5" style="margin-bottom:20px;">
      <div class="card kpi-card" style="--kpi-accent:#2675F5;">
        <div class="kpi-top">
          <div class="kpi-icon" style="color:#2675F5;background:rgba(38,117,245,0.11);">${ICONS.students}</div>
          <span class="kpi-trend">${s.enrolled_face_students} SFace</span>
        </div>
        <div class="kpi-value" data-count="${s.total_students}">0</div>
        <div class="kpi-label">Total Enrolled Students</div>
      </div>

      <div class="card kpi-card" style="--kpi-accent:#16BD85;">
        <div class="kpi-top">
          <div class="kpi-icon" style="color:#16BD85;background:rgba(22,189,133,0.12);">${ICONS.checkCircle}</div>
          <span class="kpi-trend">${s.late_today} late</span>
        </div>
        <div class="kpi-value text-success" data-count="${s.present_today}">0</div>
        <div class="kpi-label">Present Today</div>
      </div>

      <div class="card kpi-card" style="--kpi-accent:#F45F83;">
        <div class="kpi-top">
          <div class="kpi-icon" style="color:#F45F83;background:rgba(244,95,131,0.12);">${ICONS.alert}</div>
          <span class="kpi-trend warn">${s.total_students ? Math.round((s.absent_today / s.total_students) * 100) : 0}%</span>
        </div>
        <div class="kpi-value text-danger" data-count="${s.absent_today}">0</div>
        <div class="kpi-label">Absent Today</div>
      </div>

      <div class="card kpi-card" style="--kpi-accent:#12CBEA;">
        <div class="kpi-top">
          <div class="kpi-icon" style="color:#079CB8;background:rgba(18,203,234,0.13);">${ICONS.percent}</div>
          <span class="kpi-trend ${s.rate_delta < 0 ? "warn" : ""}">${s.rate_delta >= 0 ? "+" : ""}${s.rate_delta}% vs prev</span>
        </div>
        <div class="kpi-value" data-count="${s.attendance_rate}" data-suffix="%">0%</div>
        <div class="kpi-label">Attendance Rate</div>
      </div>

      <div class="card kpi-card" style="--kpi-accent:#8055F5;">
        <div class="kpi-top">
          <div class="kpi-icon" style="color:#8055F5;background:rgba(128,85,245,0.12);">${ICONS.scan}</div>
          <span class="kpi-trend">${s.verification_accuracy}% acc</span>
        </div>
        <div class="kpi-value" data-count="${s.verifications_ok}">0</div>
        <div class="kpi-label">Successful Verifications</div>
      </div>
    </div>

    <div class="grid grid-sidebar-split" style="margin-bottom:18px;">
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">${ICONS.analytics} Daily Attendance Rate</div>
            <div class="card-subtitle">14-day rolling attendance trend across campus</div>
          </div>
          <span class="badge badge-cyan">Live SQLite</span>
        </div>
        <div class="chart-box"><canvas id="chart-daily"></canvas></div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">Present vs Absent Today</div>
            <div class="card-subtitle">Real-time distribution snapshot</div>
          </div>
        </div>
        <div class="chart-box"><canvas id="chart-doughnut"></canvas></div>
      </div>
    </div>

    <div class="grid grid-2" style="margin-bottom:18px;">
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">Department-wise Attendance</div>
            <div class="card-subtitle">Today's verification percentage by department</div>
          </div>
        </div>
        <div class="chart-box chart-box-sm"><canvas id="chart-dept"></canvas></div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">Weekly Attendance Volume</div>
            <div class="card-subtitle">Present vs absent headcount comparison</div>
          </div>
        </div>
        <div class="chart-box chart-box-sm"><canvas id="chart-weekly"></canvas></div>
      </div>
    </div>

    <div class="grid grid-sidebar-split">
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">${ICONS.history} Recent Recognitions</div>
            <div class="card-subtitle">Latest biometric vector verification attempts</div>
          </div>
          <button class="btn btn-sm" data-nav="history">View History</button>
        </div>
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>Student</th>
                <th>Roll Number</th>
                <th>Timestamp</th>
                <th>Confidence</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              ${data.recent_recognitions.length ? data.recent_recognitions.map((r) => `
                <tr>
                  <td>
                    <div style="display:flex;align-items:center;gap:9px;">
                      ${r.thumbnail_b64 ? `<img src="${r.thumbnail_b64}" class="avatar-img" style="width:30px;height:30px;border-radius:8px;" />` : `<div class="avatar" style="width:30px;height:30px;border-radius:8px;">?</div>`}
                      <div>
                        <div style="font-weight:600;">${escapeHtml(r.full_name || "UNKNOWN FACE")}</div>
                      </div>
                    </div>
                  </td>
                  <td class="mono text-muted">${escapeHtml(r.roll_number || "—")}</td>
                  <td class="text-muted" style="font-size:12px;">${formatDateTime(r.timestamp)}</td>
                  <td class="mono ${r.matched ? "text-cyan" : "text-warning"}">${r.confidence != null ? `${r.confidence}%` : "—"}</td>
                  <td>
                    ${r.matched
                      ? `<span class="badge badge-success">Verified</span>`
                      : `<span class="badge badge-warning">Unmatched</span>`}
                  </td>
                </tr>
              `).join("") : `<tr><td colspan="5" class="text-muted">No recognition logs yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div style="display:flex;flex-direction:column;gap:16px;">
        <div class="card">
          <div class="card-header" style="margin-bottom:12px;">
            <div class="card-title">${ICONS.cpu} System Health</div>
          </div>
          <div class="health-item">
            <div><div class="health-name">Camera Subsystem</div><div class="health-desc">${escapeHtml(sh.camera)}</div></div>
            <span class="badge badge-success">OK</span>
          </div>
          <div class="health-item">
            <div><div class="health-name">Recognition Engine</div><div class="health-desc">${escapeHtml(sh.engine)}</div></div>
            <span class="badge ${sh.engine_ready ? "badge-cyan" : "badge-danger"}">${sh.engine_ready ? "READY" : "ERROR"}</span>
          </div>
          <div class="health-item">
            <div><div class="health-name">Database Connection</div><div class="health-desc">${escapeHtml(sh.database)} (${sh.db_size_kb} KB)</div></div>
            <span class="badge badge-success">LIVE</span>
          </div>
          <div class="health-item">
            <div><div class="health-name">Biometric Storage</div><div class="health-desc">${escapeHtml(sh.biometric_storage)}</div></div>
            <span class="badge badge-violet">LOCAL</span>
          </div>
        </div>
      </div>
    </div>
  `;

  container.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => navigate(btn.dataset.nav));
  });

  const renderCharts = () => {
    drawLineChart(
      container.querySelector("#chart-daily"),
      data.charts.daily.map((d) => d.label),
      data.charts.daily.map((d) => d.rate),
      { max: 100, suffix: "%" }
    );
    drawDoughnutChart(
      container.querySelector("#chart-doughnut"),
      [
        { label: "Present", value: data.charts.doughnut.present, color: "#16BD85" },
        { label: "Late", value: data.charts.doughnut.late, color: "#FFB547" },
        { label: "Absent", value: data.charts.doughnut.absent, color: "#F45F83" },
      ],
      `${s.attendance_rate}%`,
      "Present Rate"
    );
    drawBarChart(
      container.querySelector("#chart-dept"),
      data.charts.departments.map((d) => d.short),
      data.charts.departments.map((d) => d.rate),
      { max: 100, suffix: "%" }
    );
    drawMultiBarChart(
      container.querySelector("#chart-weekly"),
      data.charts.weekly.map((d) => d.label),
      data.charts.weekly.map((d) => d.present),
      data.charts.weekly.map((d) => d.absent)
    );
  };

  // Smooth animated counter roll-ups for KPI statistics
  container.querySelectorAll("[data-count]").forEach((el) => {
    const target = Number(el.dataset.count || 0);
    const suffix = el.dataset.suffix || "";
    const isFloat = !Number.isInteger(target);
    const start = performance.now();
    const dur = 620;
    const step = (now) => {
      const t = Math.min(1, (now - start) / dur);
      const val = target * (1 - Math.pow(1 - t, 3));
      el.textContent = (isFloat ? val.toFixed(1) : Math.round(val)) + suffix;
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });

  requestAnimationFrame(renderCharts);
  const onResize = () => {
    if (document.body.contains(container.querySelector("#chart-daily"))) renderCharts();
    else window.removeEventListener("resize", onResize);
  };
  window.addEventListener("resize", onResize);
}
