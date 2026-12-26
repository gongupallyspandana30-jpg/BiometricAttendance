// Admin: Create Student Account (NO admin webcam capture — students self-enroll from their Student Dashboard)
import { api, escapeHtml, showToast } from "../api.js";
import { ICONS } from "../icons.js";

const DEFAULT_DEPARTMENTS = [
  "Computer Science & Engineering",
  "Artificial Intelligence & Data Science",
  "Electronics & Communication",
  "Information Technology",
  "Mechanical Engineering",
  "Civil Engineering",
];

export async function renderEnrollment(container, navigate) {
  let departments = [...DEFAULT_DEPARTMENTS];
  try {
    const sRes = await api("/api/settings");
    if (Array.isArray(sRes.settings?.departments) && sRes.settings.departments.length) {
      departments = sRes.settings.departments;
    }
  } catch {}

  let created = null;

  function render() {
    if (created) {
      container.innerHTML = `
        <div class="card card-glow" style="max-width:640px;margin:0 auto;text-align:center;padding:34px;">
          <div class="success-burst">${ICONS.checkCircle.replace("<svg ", `<svg width="40" height="40" `)}</div>
          <h2 style="margin:0 0 6px;font-size:23px;">Student Account Created</h2>
          <p class="text-muted" style="margin:0 0 20px;">
            Biometric status is set to <span class="badge badge-blue">Not Enrolled</span>. The student will capture and enroll their own face after logging into their Student Dashboard.
          </p>

          <div style="text-align:left;padding:18px;border-radius:14px;background:var(--bg-soft);border:1px solid var(--border);margin-bottom:20px;font-size:13px;">
            <div style="font-size:17px;font-weight:800;margin-bottom:4px;">${escapeHtml(created.full_name)}</div>
            <div class="mono text-blue" style="margin-bottom:8px;">${escapeHtml(created.roll_number)} · ${escapeHtml(created.email)}</div>
            <div>
              Login Credentials:
              ${created.account_created
                ? `<strong class="text-success">Active</strong> (Roll No: <span class="mono">${escapeHtml(created.roll_number)}</span> + assigned password)`
                : `<span class="text-warning">Student can activate on Login → Student → First time? Set password</span>`}
            </div>
          </div>

          <div class="toolbar-group" style="justify-content:center;">
            <button class="btn btn-primary" id="ac-go-students">${ICONS.students} View Student Management</button>
            <button class="btn" id="ac-another">Add Another Student</button>
          </div>
        </div>
      `;
      container.querySelector("#ac-go-students").onclick = () => navigate("students");
      container.querySelector("#ac-another").onclick = () => { created = null; render(); };
      return;
    }

    container.innerHTML = `
      <div class="card" style="max-width:860px;margin:0 auto;">
        <div class="card-header">
          <div>
            <div class="card-title">${ICONS.enroll} Add Student Account</div>
            <div class="card-subtitle">Create a student record &amp; login credentials. Students independently enroll their own face inside their Student Dashboard.</div>
          </div>
          <span class="badge badge-blue">Self-Enrollment Mode</span>
        </div>

        <div class="auth-status" style="margin:0 0 18px;border-color:rgba(38,117,245,0.28);background:var(--blue-soft);color:var(--blue);">
          ${ICONS.shield}
          <span>Administrators no longer capture student faces. After you create the account, the student logs in and uses <strong>My Face Enrollment</strong> with their own webcam and consent.</span>
        </div>

        <form id="ac-form">
          <div class="grid grid-2" style="margin-bottom:16px;">
            <div class="field"><label>Full Name *</label><input id="ac-name" class="input" placeholder="e.g., Ananya Sharma" required /></div>
            <div class="field"><label>Roll Number *</label><input id="ac-roll" class="input mono" placeholder="e.g., FM26-CSE-101" required /></div>
            <div class="field"><label>Department *</label>
              <select id="ac-dept" class="select">
                ${departments.map((d) => `<option value="${escapeHtml(d)}">${escapeHtml(d)}</option>`).join("")}
              </select>
            </div>
            <div class="field"><label>Course *</label><input id="ac-course" class="input" value="B.Tech CSE" required /></div>
            <div class="field"><label>Academic Year *</label>
              <select id="ac-year" class="select">
                ${["1st Year", "2nd Year", "3rd Year", "4th Year", "M.Tech", "Ph.D"].map((y) => `<option ${y === "3rd Year" ? "selected" : ""}>${y}</option>`).join("")}
              </select>
            </div>
            <div class="field"><label>Section *</label>
              <select id="ac-sec" class="select">
                ${["A", "B", "C", "D"].map((s) => `<option>${s}</option>`).join("")}
              </select>
            </div>
            <div class="field"><label>Email Address *</label><input id="ac-email" class="input" type="email" placeholder="student@university.edu" required /></div>
            <div class="field"><label>Phone Number</label><input id="ac-phone" class="input" placeholder="+91 98765 43210" /></div>
            <div class="field" style="grid-column:1 / -1;">
              <label>Student Portal Password (optional — min 6 chars)</label>
              <input id="ac-pw" class="input" type="password" placeholder="Leave blank to let the student set their own password on first login" />
            </div>
          </div>

          <label class="checkbox" style="margin-bottom:18px;display:flex;color:var(--text);">
            <input type="checkbox" id="ac-alt" />
            <span>Allow alternative non-biometric (Manual / Student ID) attendance option</span>
          </label>

          <div style="display:flex;justify-content:flex-end;gap:10px;">
            <button type="button" class="btn" id="ac-cancel">Cancel</button>
            <button type="submit" class="btn btn-primary btn-lg" id="ac-submit">${ICONS.enroll} Create Student Account</button>
          </div>
        </form>
      </div>
    `;

    container.querySelector("#ac-cancel").onclick = () => navigate("students");
    container.querySelector("#ac-form").onsubmit = async (e) => {
      e.preventDefault();
      const pw = container.querySelector("#ac-pw").value;
      if (pw && pw.length < 6) {
        showToast("Portal password must be at least 6 characters.", "warning");
        return;
      }
      const btn = container.querySelector("#ac-submit");
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner"></span> Creating Account...`;
      try {
        created = await api("/api/admin/students", {
          method: "POST",
          body: {
            full_name: container.querySelector("#ac-name").value.trim(),
            roll_number: container.querySelector("#ac-roll").value.trim().toUpperCase(),
            department: container.querySelector("#ac-dept").value,
            course: container.querySelector("#ac-course").value.trim(),
            academic_year: container.querySelector("#ac-year").value,
            section: container.querySelector("#ac-sec").value,
            email: container.querySelector("#ac-email").value.trim(),
            phone: container.querySelector("#ac-phone").value.trim(),
            alt_attendance_opt_in: container.querySelector("#ac-alt").checked,
            portal_password: pw,
          },
        });
        showToast(`Student account created for ${created.full_name}.`, "success");
        render();
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
        btn.textContent = "Create Student Account";
      }
    };
  }

  render();
}
