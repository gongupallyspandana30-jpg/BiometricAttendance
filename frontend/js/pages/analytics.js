// Analytics & Reports Page
import { api, downloadCSV, escapeHtml } from "../api.js";
import { drawBarChart, drawLineChart } from "../charts.js";
import { ICONS } from "../icons.js";

export async function renderAnalytics(container) {
  container.innerHTML = `<div class="loading-center"><span class="spinner"></span><span>Generating analytical reports...</span></div>`;
  const data = await api("/api/analytics");

  container.innerHTML = `
    <div class="toolbar">
      <div>
        <span class="badge badge-cyan">REPORT WINDOW: ${escapeHtml(data.date_range[0] || "N/A")} → ${escapeHtml(data.date_range[1] || "N/A")}</span>
        <span class="badge badge-violet" style="margin-left:6px;">${data.total_days} Active Days</span>
      </div>
      <div class="toolbar-group">
        <button class="btn btn-sm" id="an-print">Print Report</button>
        <button class="btn btn-primary btn-sm" id="an-csv">${ICONS.download} Export Attendance CSV</button>
      </div>
    </div>

    <div class="grid grid-2" style="margin-bottom:18px;">
      <div class="card">
        <div class="card-header"><div><div class="card-title">Daily Attendance Rate Trend</div><div class="card-subtitle">Campus-wide percentage over recorded sessions</div></div></div>
        <div class="chart-box"><canvas id="an-line"></canvas></div>
      </div>
      <div class="card">
        <div class="card-header"><div><div class="card-title">Average Attendance by Department</div><div class="card-subtitle">Cumulative consistency across all days</div></div></div>
        <div class="chart-box"><canvas id="an-bar"></canvas></div>
      </div>
    </div>

    <div class="grid grid-sidebar-split">
      <div class="card">
        <div class="card-header"><div><div class="card-title">Student Attendance Consistency Leaderboard</div><div class="card-subtitle">Sorted by cumulative attendance percentage</div></div></div>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Student</th><th>Dept</th><th>Present</th><th>Late</th><th>Absent</th><th>Avg Conf</th><th>Rate</th></tr></thead>
            <tbody>
              ${data.student_consistency.map((s) => `
                <tr>
                  <td><strong>${escapeHtml(s.full_name)}</strong> <span class="mono text-muted" style="font-size:11px;">${escapeHtml(s.roll_number)}</span></td>
                  <td class="text-muted">${escapeHtml(s.short_dept)}</td>
                  <td class="mono text-success">${s.present_days}</td>
                  <td class="mono text-warning">${s.late_days}</td>
                  <td class="mono text-danger">${s.absent_days}</td>
                  <td class="mono text-cyan">${s.avg_confidence != null ? `${s.avg_confidence}%` : "—"}</td>
                  <td><span class="badge ${s.rate >= 85 ? "badge-success" : s.rate >= 75 ? "badge-warning" : "badge-danger"}">${s.rate}%</span></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div style="display:flex;flex-direction:column;gap:16px;">
        <div class="card">
          <div class="card-header"><div class="card-title text-warning">${ICONS.alert} Below 75% Attendance Alert</div></div>
          ${data.at_risk_students.length ? data.at_risk_students.map((s) => `
            <div class="health-item">
              <div><div class="health-name">${escapeHtml(s.full_name)}</div><div class="health-desc">${escapeHtml(s.roll_number)} · ${escapeHtml(s.short_dept)}</div></div>
              <span class="badge badge-danger">${s.rate}%</span>
            </div>
          `).join("") : `<div class="auth-status success">${ICONS.checkCircle} All students meet the 75% minimum attendance threshold.</div>`}
        </div>

        <div class="card">
          <div class="card-header"><div class="card-title">Verification Method Breakdown</div></div>
          ${data.methods.map((m) => `
            <div class="health-item">
              <div class="health-name">${escapeHtml(m.method)}</div>
              <span class="mono text-cyan" style="font-weight:700;">${m.cnt}</span>
            </div>
          `).join("")}
        </div>
      </div>
    </div>
  `;

  container.querySelector("#an-csv").onclick = () => downloadCSV("/api/export/attendance.csv", "face_matrix_attendance.csv");
  container.querySelector("#an-print").onclick = () => window.print();

  requestAnimationFrame(() => {
    drawLineChart(container.querySelector("#an-line"), data.daily_trend.map((d) => d.label), data.daily_trend.map((d) => d.rate), { max: 100, suffix: "%", color: "#2675F5", fillStart: "rgba(38,117,245,0.22)" });
    drawBarChart(container.querySelector("#an-bar"), data.department_summary.map((d) => d.short), data.department_summary.map((d) => d.avg_rate), { max: 100, suffix: "%" });
  });
}
