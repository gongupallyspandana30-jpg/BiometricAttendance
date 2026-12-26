// Attendance History Log
import { api, downloadCSV, escapeHtml, formatTime } from "../api.js";
import { ICONS } from "../icons.js";

export async function renderHistory(container) {
  let filters = { search: "", department: "", status: "", date_from: "", date_to: "" };

  container.innerHTML = `
    <div class="card">
      <div class="toolbar">
        <div class="toolbar-group">
          <input id="h-search" class="input" placeholder="Search name or roll..." style="width:200px;" />
          <select id="h-dept" class="select" style="width:210px;"><option value="">All Departments</option></select>
          <select id="h-status" class="select" style="width:140px;">
            <option value="">All Status</option>
            <option value="Present">Present</option>
            <option value="Late">Late</option>
          </select>
          <input id="h-from" class="input" type="date" style="width:150px;" />
          <input id="h-to" class="input" type="date" style="width:150px;" />
        </div>
        <button class="btn btn-primary btn-sm" id="h-export">${ICONS.download} Export CSV</button>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>Date</th><th>Time</th><th>Roll No</th><th>Student</th><th>Department</th><th>Status</th><th>Method</th><th>Confidence</th></tr>
          </thead>
          <tbody id="h-tbody"><tr><td colspan="8" class="text-muted">Loading...</td></tr></tbody>
        </table>
      </div>
    </div>
  `;

  async function load() {
    const qs = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => { if (v) qs.set(k, v); });
    const data = await api(`/api/attendance/history?${qs.toString()}`);
    const sel = container.querySelector("#h-dept");
    if (sel.options.length <= 1) {
      data.departments.forEach((d) => {
        const o = document.createElement("option");
        o.value = d; o.textContent = d; sel.appendChild(o);
      });
    }
    const tb = container.querySelector("#h-tbody");
    if (!data.records.length) {
      tb.innerHTML = `<tr><td colspan="8" class="text-muted">No attendance records match your filters.</td></tr>`;
      return;
    }
    tb.innerHTML = data.records.map((r) => `
      <tr>
        <td class="mono">${escapeHtml(r.attendance_date)}</td>
        <td class="mono text-muted" style="font-size:12px;">${formatTime(r.timestamp)}</td>
        <td class="mono text-cyan">${escapeHtml(r.roll_number)}</td>
        <td><strong>${escapeHtml(r.full_name)}</strong></td>
        <td class="text-muted" style="font-size:12px;">${escapeHtml(r.department)}</td>
        <td><span class="badge ${r.status === "Present" ? "badge-success" : "badge-warning"}">${escapeHtml(r.status)}</span></td>
        <td style="font-size:12px;">${escapeHtml(r.method)}</td>
        <td class="mono text-cyan">${r.confidence != null ? `${r.confidence}%` : "—"}</td>
      </tr>
    `).join("");
  }

  let t;
  container.querySelector("#h-search").oninput = (e) => { clearTimeout(t); t = setTimeout(() => { filters.search = e.target.value; load(); }, 220); };
  container.querySelector("#h-dept").onchange = (e) => { filters.department = e.target.value; load(); };
  container.querySelector("#h-status").onchange = (e) => { filters.status = e.target.value; load(); };
  container.querySelector("#h-from").onchange = (e) => { filters.date_from = e.target.value; load(); };
  container.querySelector("#h-to").onchange = (e) => { filters.date_to = e.target.value; load(); };
  container.querySelector("#h-export").onclick = () => downloadCSV("/api/export/attendance.csv", "face_matrix_attendance.csv");

  await load();
}
