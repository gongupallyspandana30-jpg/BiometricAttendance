// Privacy, Informed Consent & Security Audit Page
import { api, escapeHtml, formatDateTime } from "../api.js";
import { ICONS } from "../icons.js";

export async function renderPrivacy(container) {
  container.innerHTML = `<div class="loading-center"><span class="spinner"></span><span>Loading privacy &amp; security audit...</span></div>`;
  const data = await api("/api/privacy/overview");
  const m = data.metrics;

  container.innerHTML = `
    <div class="grid grid-4" style="margin-bottom:18px;">
      <div class="card kpi-card" style="--kpi-accent:#16BD85;"><div class="kpi-value text-success">${m.consent_rate}%</div><div class="kpi-label">Informed Consent Rate (${m.consented_count}/${m.total_students})</div></div>
      <div class="card kpi-card" style="--kpi-accent:#8055F5;"><div class="kpi-value">${m.alt_attendance_opt_in}</div><div class="kpi-label">Alternative ID Opt-Ins</div></div>
      <div class="card kpi-card" style="--kpi-accent:#12CBEA;"><div class="kpi-value">${m.stored_templates}</div><div class="kpi-label">Local SFace Templates</div></div>
      <div class="card kpi-card" style="--kpi-accent:#2675F5;"><div class="kpi-value">${m.retention_days}d</div><div class="kpi-label">Configured Retention Window</div></div>
    </div>

    <div class="grid grid-2" style="margin-bottom:18px;">
      <div class="card">
        <div class="card-header"><div class="card-title text-success">${ICONS.shield} Security Controls &amp; Architecture</div></div>
        ${data.security_posture.map((c) => `
          <div class="health-item">
            <div><div class="health-name">${escapeHtml(c.control)}</div><div class="health-desc">${escapeHtml(c.detail)}</div></div>
            <span class="badge badge-success">${escapeHtml(c.status)}</span>
          </div>
        `).join("")}
      </div>

      <div class="card">
        <div class="card-header"><div class="card-title">Security Audit Log</div><span class="badge badge-cyan">Last 40 Events</span></div>
        <div style="max-height:360px;overflow-y:auto;">
          <table class="table">
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Details</th></tr></thead>
            <tbody>
              ${data.audit_logs.map((l) => `
                <tr>
                  <td class="mono text-muted" style="font-size:11px;white-space:nowrap;">${formatDateTime(l.timestamp)}</td>
                  <td class="mono">${escapeHtml(l.actor)}</td>
                  <td><span class="badge badge-blue" style="font-size:10px;">${escapeHtml(l.action)}</span></td>
                  <td class="text-muted" style="font-size:11.5px;">${escapeHtml(l.details || l.target || "—")}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-header"><div class="card-title">Student Informed Consent Ledger</div></div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>Roll No</th><th>Student</th><th>Department</th><th>Biometric Consent</th><th>Alt ID Option</th><th>Timestamp</th></tr></thead>
          <tbody>
            ${data.consent_ledger.map((c) => `
              <tr>
                <td class="mono text-cyan">${escapeHtml(c.roll_number)}</td>
                <td>${escapeHtml(c.full_name)}</td>
                <td class="text-muted" style="font-size:12px;">${escapeHtml(c.department)}</td>
                <td>${c.consent_given ? `<span class="badge badge-success">Granted</span>` : `<span class="badge badge-warning">Pending</span>`}</td>
                <td>${c.alt_attendance_opt_in ? `<span class="badge badge-violet">Opted In</span>` : `<span class="text-dim">—</span>`}</td>
                <td class="text-muted" style="font-size:11.5px;">${formatDateTime(c.consent_timestamp)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}
