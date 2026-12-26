// Live Attendance Control Board (with alternative manual/ID attendance option)
import { api, escapeHtml, formatTime, showToast } from "../api.js";
import { ICONS } from "../icons.js";

export async function renderLiveAttendance(container, navigate) {
  let statusFilter = "all";
  let data = null;

  async function load() {
    data = await api("/api/attendance/live");
    render();
  }

  function render() {
    const s = data.summary;
    const filtered = data.records.filter((r) => statusFilter === "all" || r.today_status === statusFilter);

    container.innerHTML = `
      <div class="grid grid-4" style="margin-bottom:18px;">
        <div class="card kpi-card" style="--kpi-accent:#2675F5;"><div class="kpi-value">${s.total}</div><div class="kpi-label">Total Roster (${escapeHtml(data.date)})</div></div>
        <div class="card kpi-card" style="--kpi-accent:#16BD85;"><div class="kpi-value text-success">${s.present}</div><div class="kpi-label">Present On Time</div></div>
        <div class="card kpi-card" style="--kpi-accent:#FFB547;"><div class="kpi-value text-warning">${s.late}</div><div class="kpi-label">Marked Late</div></div>
        <div class="card kpi-card" style="--kpi-accent:#F45F83;"><div class="kpi-value text-danger">${s.absent}</div><div class="kpi-label">Pending / Absent</div></div>
      </div>

      <div class="card">
        <div class="toolbar">
          <div class="toolbar-group">
            <button class="tab-btn ${statusFilter === "all" ? "active" : ""}" data-filter="all">All (${s.total})</button>
            <button class="tab-btn ${statusFilter === "Present" ? "active" : ""}" data-filter="Present">Present (${s.present})</button>
            <button class="tab-btn ${statusFilter === "Late" ? "active" : ""}" data-filter="Late">Late (${s.late})</button>
            <button class="tab-btn ${statusFilter === "Absent" ? "active" : ""}" data-filter="Absent">Absent (${s.absent})</button>
          </div>
          <div class="toolbar-group">
            <button class="btn btn-sm" id="live-refresh">${ICONS.refresh} Refresh</button>
            <button class="btn btn-primary btn-sm" id="live-scan">${ICONS.scan} Open Scanner</button>
          </div>
        </div>

        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr><th>Student</th><th>Roll No</th><th>Department</th><th>Status</th><th>Time</th><th>Method</th><th>Quick Mark (Alt ID / Override)</th></tr>
            </thead>
            <tbody>
              ${filtered.map((r) => `
                <tr>
                  <td>
                    <div style="display:flex;align-items:center;gap:9px;">
                      ${r.thumbnail_b64 ? `<img src="${r.thumbnail_b64}" class="avatar-img" style="width:32px;height:32px;" />` : `<div class="avatar" style="width:32px;height:32px;border-radius:9px;">${escapeHtml(r.full_name.slice(0,2).toUpperCase())}</div>`}
                      <div>
                        <strong>${escapeHtml(r.full_name)}</strong>
                        ${r.alt_attendance_opt_in ? `<span class="badge badge-violet" style="font-size:9px;">ALT ID</span>` : ""}
                      </div>
                    </div>
                  </td>
                  <td class="mono text-muted">${escapeHtml(r.roll_number)}</td>
                  <td class="text-muted" style="font-size:12px;">${escapeHtml(r.department)}</td>
                  <td>
                    <span class="badge ${r.today_status === "Present" ? "badge-success" : r.today_status === "Late" ? "badge-warning" : "badge-danger"}">
                      ${escapeHtml(r.today_status)}
                    </span>
                  </td>
                  <td class="mono text-muted" style="font-size:12px;">${formatTime(r.marked_at)}</td>
                  <td style="font-size:12px;">${escapeHtml(r.method || "—")}${r.confidence ? ` <span class="mono text-cyan">(${r.confidence}%)</span>` : ""}</td>
                  <td>
                    <div style="display:flex;gap:5px;">
                      <button class="btn btn-sm btn-success" data-mark="${r.id}" data-status="Present">Present</button>
                      <button class="btn btn-sm" data-mark="${r.id}" data-status="Late">Late</button>
                      <button class="btn btn-sm btn-danger" data-mark="${r.id}" data-status="Absent">Absent</button>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelectorAll("[data-filter]").forEach((b) => {
      b.onclick = () => { statusFilter = b.dataset.filter; render(); };
    });
    container.querySelector("#live-refresh").onclick = load;
    container.querySelector("#live-scan").onclick = () => navigate("recognition");
    container.querySelectorAll("[data-mark]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          const res = await api("/api/attendance/manual", {
            method: "POST",
            body: {
              student_id: Number(btn.dataset.mark),
              status: btn.dataset.status,
              method: "Alternative ID / Manual",
              attendance_date: data.date,
            },
          });
          showToast(`${res.student.full_name} → ${btn.dataset.status}`, "success");
          await load();
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    });
  }

  container.innerHTML = `<div class="loading-center"><span class="spinner"></span><span>Loading today's attendance board...</span></div>`;
  await load();
}
