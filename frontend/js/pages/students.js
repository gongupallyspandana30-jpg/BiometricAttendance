// Admin Student Management — Accounts, Enrollment Approval, Re-enrollment Requests & Password Resets
import { api, closeModal, downloadCSV, escapeHtml, openModal, showToast } from "../api.js";
import { drawPixelMatrixCanvas } from "../charts.js";
import { ICONS } from "../icons.js";

function enrollmentBadge(status) {
  if (status === "Enrolled") return `<span class="badge badge-success">Enrolled</span>`;
  if (status === "Enrollment Pending") return `<span class="badge badge-warning">Enrollment Pending</span>`;
  if (status === "Re-enrollment Required") return `<span class="badge badge-danger">Re-enrollment Required</span>`;
  return `<span class="badge badge-blue">Not Enrolled</span>`;
}

export async function renderStudents(container, navigate) {
  let search = "";
  let department = "";
  let statusFilter = "";
  let data = { students: [], departments: [] };

  async function load() {
    const qs = new URLSearchParams();
    if (search) qs.set("search", search);
    if (department) qs.set("department", department);
    if (statusFilter) qs.set("enrollment_status", statusFilter);
    data = await api(`/api/students?${qs.toString()}`);
    renderTable();
  }

  container.innerHTML = `
    <div class="card">
      <div class="toolbar">
        <div class="toolbar-group">
          <input id="st-search" class="input" placeholder="Search name, roll no, email..." style="width:240px;" />
          <select id="st-dept" class="select" style="width:220px;"><option value="">All Departments</option></select>
          <select id="st-enr-filter" class="select" style="width:205px;">
            <option value="">All Enrollment Statuses</option>
            <option value="Enrolled">Enrolled</option>
            <option value="Enrollment Pending">Enrollment Pending</option>
            <option value="Not Enrolled">Not Enrolled</option>
            <option value="Re-enrollment Required">Re-enrollment Required</option>
          </select>
        </div>
        <div class="toolbar-group">
          <button class="btn btn-sm" id="st-export">${ICONS.download} Export CSV</button>
          <button class="btn btn-primary btn-sm" id="st-add">${ICONS.enroll} Add Student Account</button>
        </div>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>Student</th><th>Roll Number</th><th>Department</th><th>Login</th><th>Enrollment Status</th><th>Quality</th><th>Attendance</th><th>Actions</th></tr>
          </thead>
          <tbody id="st-tbody"></tbody>
        </table>
      </div>
    </div>
  `;

  function renderTable() {
    const sel = container.querySelector("#st-dept");
    if (sel.options.length <= 1 && data.departments.length) {
      data.departments.forEach((d) => {
        const o = document.createElement("option");
        o.value = d; o.textContent = d; sel.appendChild(o);
      });
    }
    const tb = container.querySelector("#st-tbody");
    if (!data.students.length) {
      tb.innerHTML = `<tr><td colspan="8" class="text-muted">No matching students found.</td></tr>`;
      return;
    }
    tb.innerHTML = data.students.map((s) => `
      <tr>
        <td>
          <div style="display:flex;align-items:center;gap:10px;">
            ${s.thumbnail_b64 ? `<img src="${s.thumbnail_b64}" class="avatar-img" />` : `<div class="avatar">${escapeHtml(s.full_name.slice(0,2).toUpperCase())}</div>`}
            <div>
              <strong>${escapeHtml(s.full_name)}</strong>
              <div style="font-size:11.5px;color:var(--text-muted);">${escapeHtml(s.email)}</div>
            </div>
          </div>
        </td>
        <td class="mono text-blue">${escapeHtml(s.roll_number)}</td>
        <td style="font-size:12.5px;">${escapeHtml(s.department)}</td>
        <td>
          ${s.has_login_account
            ? `<span class="badge badge-success">Active</span>`
            : `<span class="badge badge-warning">No Password</span>`}
        </td>
        <td>
          ${enrollmentBadge(s.enrollment_status)}
          ${s.enrollment_note ? `<div class="text-muted" style="font-size:10.5px;margin-top:3px;">${escapeHtml(s.enrollment_note)}</div>` : ""}
        </td>
        <td class="mono">${s.has_sface_template && s.quality_score != null ? `${s.quality_score}%` : "—"}</td>
        <td>
          <div style="display:flex;align-items:center;gap:8px;min-width:100px;">
            <div class="progress-track" style="height:6px;flex:1;"><div class="progress-fill" style="width:${s.attendance_rate}%;"></div></div>
            <span class="mono" style="font-size:12px;">${s.attendance_rate}%</span>
          </div>
        </td>
        <td>
          <div style="display:flex;gap:5px;flex-wrap:wrap;">
            <button class="btn btn-sm" data-view="${s.id}" title="View Profile">Profile</button>
            ${s.enrollment_status === "Enrollment Pending"
              ? `<button class="btn btn-sm btn-success" data-approve="${s.id}" title="Approve student face enrollment">Approve</button>`
              : ""}
            ${s.enrollment_status === "Enrolled" || s.enrollment_status === "Enrollment Pending"
              ? `<button class="btn btn-sm" data-req-reenroll="${s.id}" data-name="${escapeHtml(s.full_name)}" title="Ask student to re-enroll their face">Re-enroll</button>`
              : ""}
            <button class="btn btn-sm" data-reset-pw="${s.id}" data-name="${escapeHtml(s.full_name)}" data-roll="${escapeHtml(s.roll_number)}" title="Set or reset student portal password">PW</button>
            <button class="btn btn-sm btn-danger" data-del="${s.id}" data-name="${escapeHtml(s.full_name)}" title="Delete">${ICONS.trash}</button>
          </div>
        </td>
      </tr>
    `).join("");

    tb.querySelectorAll("[data-view]").forEach((btn) => {
      btn.onclick = async () => {
        const d = await api(`/api/students/${btn.dataset.view}`);
        const st = d.student;
        const bio = d.biometric;
        openModal(`
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;">
            <div style="display:flex;align-items:center;gap:12px;">
              ${st.thumbnail_b64 ? `<img src="${st.thumbnail_b64}" style="width:58px;height:58px;border-radius:12px;border:2px solid var(--blue);" />` : `<div class="avatar" style="width:48px;height:48px;">${escapeHtml(st.full_name.slice(0,2))}</div>`}
              <div>
                <h3 style="margin:0;">${escapeHtml(st.full_name)} ${enrollmentBadge(st.enrollment_status)}</h3>
                <div class="mono text-blue" style="font-size:12.5px;">${escapeHtml(st.roll_number)} · ${escapeHtml(st.department)}</div>
              </div>
            </div>
            <button class="btn btn-ghost btn-sm" id="st-m-close">✕</button>
          </div>
          <div class="grid grid-2" style="margin-bottom:16px;font-size:12.5px;">
            <div><span class="text-muted">Course:</span> ${escapeHtml(st.course)}</div>
            <div><span class="text-muted">Year / Section:</span> ${escapeHtml(st.academic_year)} · Sec ${escapeHtml(st.section)}</div>
            <div><span class="text-muted">Email:</span> ${escapeHtml(st.email)}</div>
            <div><span class="text-muted">Phone:</span> ${escapeHtml(st.phone || "—")}</div>
          </div>
          ${bio ? `
            <div style="padding:14px;border-radius:12px;border:1px solid var(--border);background:var(--bg-soft);display:flex;gap:14px;align-items:center;margin-bottom:16px;">
              <canvas id="st-m-canvas" width="96" height="96" style="border-radius:10px;border:1px solid var(--border-strong);"></canvas>
              <div style="flex:1;font-size:12px;">
                <div class="text-blue" style="font-weight:700;margin-bottom:4px;">Student Self-Enrolled Template (${bio.embedding_dim}-D · ${escapeHtml(bio.model_name || "legacy")})</div>
                <div class="text-muted" style="margin-bottom:6px;">Quality: <strong>${bio.quality_score}%</strong> · L2 Norm: <strong class="mono">${bio.embedding_norm}</strong> · Samples: ${bio.sample_index}</div>
                <div class="mono" style="font-size:11px;color:var(--text-secondary);word-break:break-all;">[${bio.embedding_sample.slice(0, 12).map((v) => v.toFixed(3)).join(", ")}...]</div>
              </div>
            </div>
          ` : `<div class="auth-status" style="margin-bottom:16px;">No face template enrolled yet. The student will enroll independently from their Student Dashboard.</div>`}
          <div style="font-weight:700;font-size:12.5px;margin-bottom:8px;">Recent Attendance Logs</div>
          <div style="max-height:180px;overflow-y:auto;">
            <table class="table">
              <thead><tr><th>Date</th><th>Status</th><th>Method</th><th>Confidence</th></tr></thead>
              <tbody>
                ${d.attendance.slice(0, 12).map((a) => `<tr><td class="mono">${escapeHtml(a.attendance_date)}</td><td><span class="badge ${a.status === "Present" ? "badge-success" : "badge-warning"}">${escapeHtml(a.status)}</span></td><td>${escapeHtml(a.method)}</td><td class="mono">${a.confidence ? `${a.confidence}%` : "—"}</td></tr>`).join("") || `<tr><td colspan="4" class="text-muted">No attendance recorded.</td></tr>`}
              </tbody>
            </table>
          </div>
        `, "680px");
        document.getElementById("st-m-close").onclick = closeModal;
        if (bio?.preview_16x16) drawPixelMatrixCanvas(document.getElementById("st-m-canvas"), bio.preview_16x16);
      };
    });

    tb.querySelectorAll("[data-approve]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await api(`/api/admin/students/${btn.dataset.approve}/enrollment-status`, {
            method: "POST",
            body: { status: "Enrolled", note: "" },
          });
          showToast("Face enrollment approved — status set to Enrolled.", "success");
          await load();
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    });

    tb.querySelectorAll("[data-req-reenroll]").forEach((btn) => {
      btn.onclick = () => {
        const sid = btn.dataset.reqReenroll;
        openModal(`
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
            <h3 style="margin:0;">Request Face Re-enrollment</h3>
            <button class="btn btn-ghost btn-sm" id="rr-close">✕</button>
          </div>
          <p class="text-muted" style="font-size:13px;margin-top:0;">
            Ask <strong>${escapeHtml(btn.dataset.name)}</strong> to capture fresh face samples on their next Student Dashboard login. Attendance scanning is paused until re-enrolled.
          </p>
          <div class="field" style="margin-bottom:14px;">
            <label>Reason / Note for Student (optional)</label>
            <input id="rr-note" class="input" placeholder="e.g., Poor lighting in previous sample" />
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;">
            <button class="btn" id="rr-cancel">Cancel</button>
            <button class="btn btn-danger" id="rr-confirm">Request Re-enrollment</button>
          </div>
        `, "460px");
        document.getElementById("rr-close").onclick = closeModal;
        document.getElementById("rr-cancel").onclick = closeModal;
        document.getElementById("rr-confirm").onclick = async () => {
          try {
            await api(`/api/admin/students/${sid}/enrollment-status`, {
              method: "POST",
              body: { status: "Re-enrollment Required", note: document.getElementById("rr-note").value.trim() },
            });
            closeModal();
            showToast("Re-enrollment requested.", "success");
            await load();
          } catch (err) {
            showToast(err.message, "error");
          }
        };
      };
    });

    tb.querySelectorAll("[data-reset-pw]").forEach((btn) => {
      btn.onclick = () => {
        const sid = btn.dataset.resetPw;
        openModal(`
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
            <h3 style="margin:0;">Set / Reset Student Password</h3>
            <button class="btn btn-ghost btn-sm" id="pw-close">✕</button>
          </div>
          <p class="text-muted" style="font-size:13px;margin-top:0;">
            Login Roll Number for <strong>${escapeHtml(btn.dataset.name)}</strong>: <code class="mono">${escapeHtml(btn.dataset.roll)}</code>
          </p>
          <div class="field" style="margin-bottom:14px;">
            <label>New Portal Password (min 6 characters)</label>
            <input id="sp-newpw" class="input" type="password" minlength="6" placeholder="Enter temporary password" />
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;">
            <button class="btn" id="pw-cancel">Cancel</button>
            <button class="btn btn-primary" id="pw-save">Save Password</button>
          </div>
        `, "440px");
        document.getElementById("pw-close").onclick = closeModal;
        document.getElementById("pw-cancel").onclick = closeModal;
        document.getElementById("pw-save").onclick = async () => {
          const nw = document.getElementById("sp-newpw").value;
          if (nw.length < 6) { showToast("Password must be at least 6 characters.", "warning"); return; }
          try {
            await api(`/api/admin/students/${sid}/reset-password`, { method: "POST", body: { new_password: nw } });
            closeModal();
            showToast("Student portal password updated.", "success");
            await load();
          } catch (err) {
            showToast(err.message, "error");
          }
        };
      };
    });

    tb.querySelectorAll("[data-del]").forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm(`Delete student ${btn.dataset.name} and purge their biometric template?`)) return;
        try {
          await api(`/api/students/${btn.dataset.del}`, { method: "DELETE" });
          showToast("Student and biometric template deleted.", "success");
          await load();
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    });
  }

  let debounce;
  container.querySelector("#st-search").oninput = (e) => {
    clearTimeout(debounce);
    debounce = setTimeout(() => { search = e.target.value; load(); }, 220);
  };
  container.querySelector("#st-dept").onchange = (e) => { department = e.target.value; load(); };
  container.querySelector("#st-enr-filter").onchange = (e) => { statusFilter = e.target.value; load(); };
  container.querySelector("#st-export").onclick = () => downloadCSV("/api/export/students.csv", "face_matrix_students.csv");
  container.querySelector("#st-add").onclick = () => navigate("enrollment");

  await load();
}
