// Clean, Production Settings Page — Institution, Recognition, Privacy & Data, Account + Read-Only Model Info
import { api, escapeHtml, formatDateTime, getStoredUser, getToken, showToast } from "../api.js";
import { ICONS } from "../icons.js";

export async function renderSettings(container, navigate) {
  container.innerHTML = `<div class="loading-center"><span class="spinner"></span><span>Loading system settings...</span></div>`;

  const [{ settings }, modelStatus, meRes, privacyRes, campusRes, outcomesRes] = await Promise.all([
    api("/api/settings"),
    api("/api/biometrics/model-status"),
    api("/api/auth/me"),
    api("/api/privacy/overview"),
    api("/api/admin/campus-location").catch(() => null),
    api("/api/admin/verification-outcomes").catch(() => ({ counts: {}, recent: [] })),
  ]);
  const campusCfg = campusRes || {
    institution_name: settings.institution_name || "",
    campus_latitude: settings.campus_latitude,
    campus_longitude: settings.campus_longitude,
    geofence_radius_m: settings.geofence_radius_m ?? 100,
    max_gps_accuracy_m: settings.max_gps_accuracy_m ?? 50,
    location_timeout_sec: settings.location_timeout_sec ?? 15,
    require_geofence: settings.require_geofence !== false,
    configured: settings.campus_latitude != null && settings.campus_longitude != null,
    updated_at: null,
  };
  let outcomes = outcomesRes || { counts: {}, recent: [] };

  const currentUser = meRes.user || getStoredUser() || {};
  const isAdmin = String(currentUser.role || "").toLowerCase() === "administrator";
  let staffUsers = [];
  if (isAdmin) {
    try {
      const uRes = await api("/api/admin/users");
      staffUsers = uRes.users || [];
    } catch {}
  }

  let departments = Array.isArray(settings.departments) && settings.departments.length
    ? [...settings.departments]
    : ["Computer Science & Engineering"];

  // Enumerate real webcam devices (labels appear if permission was previously granted)
  let cameras = [];
  if (navigator.mediaDevices?.enumerateDevices) {
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      cameras = all.filter((d) => d.kind === "videoinput");
    } catch {}
  }

  let activeTab = "institution";

  function renderDepartmentsList() {
    return departments.map((d, idx) => `
      <div style="display:flex;align-items:center;justify-content:space-between;padding:7px 10px;border-radius:8px;border:1px solid var(--border);background:var(--bg-soft);font-size:12.5px;">
        <span>${escapeHtml(d)}</span>
        <button type="button" class="btn btn-ghost btn-sm" data-rm-dept="${idx}" style="padding:2px 8px;color:var(--danger);" title="Remove department">✕</button>
      </div>
    `).join("");
  }

  function render() {
    container.innerHTML = `
      <div class="toolbar" style="margin-bottom:16px;">
        <div class="toolbar-group" style="flex-wrap:wrap;">
          <button class="tab-btn ${activeTab === "institution" ? "active" : ""}" data-tab="institution">Institution</button>
          <button class="tab-btn ${activeTab === "location" ? "active" : ""}" data-tab="location">Campus Location</button>
          <button class="tab-btn ${activeTab === "recognition" ? "active" : ""}" data-tab="recognition">Recognition</button>
          <button class="tab-btn ${activeTab === "privacy" ? "active" : ""}" data-tab="privacy">Privacy &amp; Data</button>
          <button class="tab-btn ${activeTab === "account" ? "active" : ""}" data-tab="account">Account</button>
        </div>
        <span class="badge ${modelStatus.ready ? "badge-success" : "badge-danger"}">
          ${modelStatus.ready ? "ENGINE READY" : "ENGINE UNAVAILABLE"}
        </span>
      </div>

      <div class="grid grid-sidebar-split">
        <div style="display:flex;flex-direction:column;gap:16px;">
          ${activeTab === "institution" ? `
            <div class="card">
              <div class="card-header">
                <div>
                  <div class="card-title">${ICONS.settings} Institution Settings</div>
                  <div class="card-subtitle">Academic configuration shared across enrollment, attendance, and reports.</div>
                </div>
              </div>
              <div class="grid grid-2" style="margin-bottom:14px;">
                <div class="field" style="grid-column:1 / -1;">
                  <label>Institution Name</label>
                  <input id="set-inst-name" class="input" value="${escapeHtml(settings.institution_name || "")}" />
                </div>
                <div class="field">
                  <label>Academic Year</label>
                  <input id="set-acad-year" class="input mono" placeholder="2026-27" value="${escapeHtml(settings.academic_year || "")}" />
                </div>
                <div class="field">
                  <label>Semester</label>
                  <select id="set-semester" class="select">
                    ${["Odd Semester", "Even Semester", "Summer Term", "Semester 1", "Semester 2"].map((sem) => `<option value="${sem}" ${settings.semester === sem ? "selected" : ""}>${sem}</option>`).join("")}
                  </select>
                </div>
              </div>

              <div class="field" style="margin-bottom:14px;">
                <label>Department Configuration</label>
                <div style="display:flex;gap:8px;margin-bottom:10px;">
                  <input id="set-dept-input" class="input" placeholder="Add new department name..." style="flex:1;" />
                  <button type="button" class="btn" id="set-dept-add">Add</button>
                </div>
                <div id="set-dept-list" style="display:flex;flex-direction:column;gap:6px;max-height:220px;overflow-y:auto;">
                  ${renderDepartmentsList()}
                </div>
              </div>

              <div style="display:flex;justify-content:flex-end;">
                <button class="btn btn-primary" id="set-save-inst">Save Institution Settings</button>
              </div>
            </div>
          ` : ""}

          ${activeTab === "location" ? `
            <div class="card">
              <div class="card-header">
                <div>
                  <div class="card-title">${ICONS.shield} Campus Location Configuration (Fixed GPS Geofence)</div>
                  <div class="card-subtitle">Fixed reference coordinates stored in the backend <code>campus</code> table. Student devices can never alter these coordinates.</div>
                </div>
                <span class="badge ${campusCfg.configured ? (campusCfg.require_geofence ? "badge-success" : "badge-blue") : "badge-warning"}">
                  ${campusCfg.configured ? (campusCfg.require_geofence ? "ACTIVE" : "DISABLED") : "NOT SET"}
                </span>
              </div>

              ${!isAdmin ? `<div class="auth-status" style="margin:0 0 14px;border-color:rgba(255,181,71,0.45);background:var(--warning-soft);color:var(--warning-dark);">Only authorized Administrators can modify campus coordinates and geofence settings.</div>` : ""}

              <div class="grid grid-2" style="margin-bottom:14px;">
                <div class="field" style="grid-column:1 / -1;">
                  <label>College / Campus Name</label>
                  <input id="loc-name" class="input" value="${escapeHtml(campusCfg.campus_name || campusCfg.institution_name || "")}" ${!isAdmin ? "disabled" : ""} />
                </div>
                <div class="field">
                  <label>Fixed Campus Latitude (-90 to 90)</label>
                  <input id="loc-lat" class="input mono" type="number" step="any" value="${campusCfg.campus_latitude != null ? campusCfg.campus_latitude : ""}" ${!isAdmin ? "disabled" : ""} />
                </div>
                <div class="field">
                  <label>Fixed Campus Longitude (-180 to 180)</label>
                  <input id="loc-lon" class="input mono" type="number" step="any" value="${campusCfg.campus_longitude != null ? campusCfg.campus_longitude : ""}" ${!isAdmin ? "disabled" : ""} />
                </div>
                <div class="field">
                  <label>Campus Geofence Radius (metres)</label>
                  <input id="loc-radius" class="input mono" type="number" min="10" max="5000" step="5" value="${campusCfg.geofence_radius_m ?? 100}" ${!isAdmin ? "disabled" : ""} />
                </div>
                <div class="field">
                  <label>Maximum Accepted GPS Accuracy (metres)</label>
                  <input id="loc-acc" class="input mono" type="number" min="5" max="5000" step="5" value="${campusCfg.max_gps_accuracy_m ?? 50}" ${!isAdmin ? "disabled" : ""} />
                  <div class="text-dim" style="font-size:11px;margin-top:3px;">50 m for phones outdoors; 300–2000 m for indoors or Wi-Fi laptops (max 5000 m).</div>
                </div>
                <div class="field">
                  <label>Location Verification Timeout (seconds)</label>
                  <input id="loc-timeout" class="input mono" type="number" min="5" max="60" value="${campusCfg.location_timeout_sec ?? 15}" ${!isAdmin ? "disabled" : ""} />
                </div>
                <div style="display:flex;align-items:flex-end;">
                  <label class="checkbox" style="margin-bottom:8px;">
                    <input id="loc-req" type="checkbox" ${campusCfg.require_geofence !== false ? "checked" : ""} ${!isAdmin ? "disabled" : ""} />
                    <span>Require GPS geofence verification before face recognition</span>
                  </label>
                </div>
              </div>

              <div style="padding:10px 12px;border-radius:10px;background:var(--bg-soft);border:1px solid var(--border);font-size:12px;color:var(--text-secondary);margin-bottom:14px;">
                <strong>Security &amp; Privacy:</strong> Student GPS coordinates are evaluated strictly in memory via the Haversine formula and are never stored permanently. Please verify campus coordinates at your actual campus entrance before production use. Last updated: <span class="mono">${campusCfg.updated_at ? formatDateTime(campusCfg.updated_at) : "Initial Seed"}</span>
              </div>

              ${isAdmin ? `
                <div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;">
                  <button type="button" class="btn" id="loc-use-current">${ICONS.live} Capture Admin Device GPS</button>
                  <button type="button" class="btn btn-primary" id="loc-save-btn">Save Campus Location</button>
                </div>
              ` : ""}
            </div>

            <div class="card">
              <div class="card-header">
                <div>
                  <div class="card-title">${ICONS.analytics} Attendance Verification Outcomes</div>
                  <div class="card-subtitle">Live server-side summary of GPS geofencing and face recognition decisions.</div>
                </div>
                <button type="button" class="btn btn-sm" id="loc-refresh-outcomes">${ICONS.refresh} Refresh</button>
              </div>
              <div class="grid grid-3" style="margin-bottom:14px;">
                <div style="padding:12px;border-radius:12px;background:var(--success-soft);border:1px solid rgba(22,189,133,0.28);">
                  <div style="font-size:11px;font-weight:700;color:var(--text-muted);text-transform:uppercase;">Location Verified</div>
                  <div class="mono" style="font-size:22px;font-weight:800;color:var(--success);">${outcomes.counts?.location_verified ?? 0}</div>
                </div>
                <div style="padding:12px;border-radius:12px;background:rgba(244,95,131,0.1);border:1px solid rgba(244,95,131,0.28);">
                  <div style="font-size:11px;font-weight:700;color:var(--text-muted);text-transform:uppercase;">Outside Campus</div>
                  <div class="mono" style="font-size:22px;font-weight:800;color:var(--danger);">${outcomes.counts?.outside_campus ?? 0}</div>
                </div>
                <div style="padding:12px;border-radius:12px;background:var(--warning-soft);border:1px solid rgba(255,181,71,0.35);">
                  <div style="font-size:11px;font-weight:700;color:var(--text-muted);text-transform:uppercase;">GPS Accuracy Insufficient</div>
                  <div class="mono" style="font-size:22px;font-weight:800;color:var(--warning-dark);">${outcomes.counts?.gps_accuracy_insufficient ?? 0}</div>
                </div>
              </div>
              <div class="grid grid-2" style="margin-bottom:14px;">
                <div style="padding:12px;border-radius:12px;background:rgba(244,95,131,0.08);border:1px solid rgba(244,95,131,0.22);">
                  <div style="font-size:11px;font-weight:700;color:var(--text-muted);text-transform:uppercase;">Face Recognition Failed</div>
                  <div class="mono" style="font-size:22px;font-weight:800;color:var(--danger);">${outcomes.counts?.face_recognition_failed ?? 0}</div>
                </div>
                <div style="padding:12px;border-radius:12px;background:var(--blue-soft);border:1px solid rgba(38,117,245,0.25);">
                  <div style="font-size:11px;font-weight:700;color:var(--text-muted);text-transform:uppercase;">Attendance Successfully Recorded</div>
                  <div class="mono" style="font-size:22px;font-weight:800;color:var(--blue);">${outcomes.counts?.attendance_recorded ?? 0}</div>
                </div>
              </div>
              <div class="table-wrap">
                <table class="table">
                  <thead><tr><th>Time</th><th>Student</th><th>Outcome</th></tr></thead>
                  <tbody>
                    ${(outcomes.recent || []).length ? outcomes.recent.map((r) => `
                      <tr>
                        <td class="mono text-muted" style="font-size:11.5px;">${formatDateTime(r.timestamp)}</td>
                        <td><strong>${escapeHtml(r.full_name)}</strong> <span class="mono text-dim" style="font-size:11px;">${escapeHtml(r.roll_number)}</span></td>
                        <td><span class="badge badge-${r.tone === "success" ? "success" : r.tone === "danger" ? "danger" : "warning"}">${escapeHtml(r.outcome)}</span></td>
                      </tr>
                    `).join("") : `<tr><td colspan="3" class="text-muted">No verification attempts recorded yet.</td></tr>`}
                  </tbody>
                </table>
              </div>
            </div>
          ` : ""}

          ${activeTab === "recognition" ? `
            <div class="card">
              <div class="card-header">
                <div>
                  <div class="card-title">${ICONS.scan} Recognition Settings</div>
                  <div class="card-subtitle">Calibrated controls actively enforced by the live verification engine.</div>
                </div>
              </div>
              <div style="display:flex;flex-direction:column;gap:14px;">
                <div class="field">
                  <label>
                    Cosine Similarity Threshold: <strong class="mono text-cyan" id="set-thr-val">${Number(settings.similarity_threshold).toFixed(2)}</strong>
                    <span class="text-dim" style="font-size:11px;margin-left:6px;">(SFace official reference: ${modelStatus.official_cosine_threshold})</span>
                  </label>
                  <input id="set-thr" type="range" min="0.30" max="0.80" step="0.01" value="${settings.similarity_threshold}" />
                  <div class="text-muted" style="font-size:11.5px;">Higher values reduce false matches; lower values tolerate more lighting/angle variation.</div>
                </div>

                <div class="grid grid-2">
                  <div class="field">
                    <label>Camera Selection</label>
                    <select id="set-cam-id" class="select">
                      <option value="">System Default Camera</option>
                      ${cameras.map((c, idx) => `<option value="${escapeHtml(c.deviceId)}" ${settings.preferred_camera_id === c.deviceId ? "selected" : ""}>${escapeHtml(c.label || `Camera ${idx + 1}`)}</option>`).join("")}
                    </select>
                  </div>
                  <div class="field">
                    <label>Recognition Timeout (seconds)</label>
                    <input id="set-timeout" class="input mono" type="number" min="5" max="60" value="${settings.recognition_timeout_sec ?? 15}" />
                  </div>
                </div>

                <div class="grid grid-2">
                  <div class="field">
                    <label>Duplicate Attendance Prevention (cooldown minutes)</label>
                    <input id="set-cool" class="input mono" type="number" min="0" max="180" value="${settings.duplicate_cooldown_minutes}" />
                  </div>
                  <div class="field">
                    <label>Late Cutoff Time (when enabled)</label>
                    <input id="set-late-time" class="input mono" type="time" value="${escapeHtml(settings.late_cutoff_time || "09:20")}" />
                  </div>
                </div>

                <label class="checkbox"><input id="set-auto" type="checkbox" ${settings.auto_mark_attendance ? "checked" : ""} /><span>Automatically mark attendance on verified live webcam scan</span></label>
                <label class="checkbox"><input id="set-live" type="checkbox" ${settings.liveness_check_enabled ? "checked" : ""} /><span>Require multi-frame liveness &amp; anti-spoof check for live attendance</span></label>
                <label class="checkbox"><input id="set-req-approval" type="checkbox" ${settings.require_enrollment_approval ? "checked" : ""} /><span>Require administrator approval for student self-enrollments</span></label>
                <label class="checkbox"><input id="set-late-en" type="checkbox" ${settings.enforce_late_cutoff ? "checked" : ""} /><span>Mark verifications after cutoff time as Late (off = always Present)</span></label>
                <label class="checkbox"><input id="set-upload-att" type="checkbox" ${settings.allow_upload_attendance ? "checked" : ""} /><span>Allow uploaded photos to mark attendance (not recommended)</span></label>

                <div style="display:flex;justify-content:flex-end;">
                  <button class="btn btn-primary" id="set-save-rec">Save Recognition Settings</button>
                </div>
              </div>
            </div>
          ` : ""}

          ${activeTab === "privacy" ? `
            <div class="card">
              <div class="card-header">
                <div>
                  <div class="card-title">${ICONS.shield} Privacy &amp; Data Settings</div>
                  <div class="card-subtitle">Manage retention policy, consent, backups, and secure deletion.</div>
                </div>
              </div>
              <div style="display:flex;flex-direction:column;gap:14px;">
                <div class="grid grid-2">
                  <div class="field">
                    <label>Biometric Data Retention Period (days)</label>
                    <input id="set-retention" class="input mono" type="number" min="30" max="1825" value="${settings.retention_days}" />
                  </div>
                  <div style="display:flex;align-items:flex-end;">
                    <label class="checkbox" style="margin-bottom:8px;">
                      <input id="set-alt" type="checkbox" ${settings.allow_alternative_attendance ? "checked" : ""} />
                      <span>Allow alternative non-biometric attendance</span>
                    </label>
                  </div>
                </div>
                <div style="display:flex;justify-content:flex-end;">
                  <button class="btn btn-primary" id="set-save-priv">Save Retention Settings</button>
                </div>

                <div style="border-top:1px solid var(--border);padding-top:14px;display:flex;flex-direction:column;gap:10px;">
                  <div class="health-item" style="margin:0;">
                    <div>
                      <div class="health-name">Consent Management</div>
                      <div class="health-desc">${privacyRes.metrics.consented_count} of ${privacyRes.metrics.total_students} students granted biometric consent (${privacyRes.metrics.consent_rate}%).</div>
                    </div>
                    <button class="btn btn-sm" id="set-open-consent">Open Consent Ledger</button>
                  </div>

                  <div class="health-item" style="margin:0;">
                    <div>
                      <div class="health-name">Database Backup</div>
                      <div class="health-desc">Download a consistent snapshot of the SQLite database (.db).</div>
                    </div>
                    <button class="btn btn-sm btn-primary" id="set-backup-btn" ${!isAdmin ? "disabled title='Administrator role required'" : ""}>${ICONS.download} Download Backup</button>
                  </div>

                  <div class="health-item" style="margin:0;">
                    <div>
                      <div class="health-name">Purge Expired Logs</div>
                      <div class="health-desc">Delete attendance &amp; recognition logs older than ${settings.retention_days} days.</div>
                    </div>
                    <button class="btn btn-sm" id="set-purge-logs-btn" ${!isAdmin ? "disabled title='Administrator role required'" : ""}>Purge Expired</button>
                  </div>
                </div>

                <div style="border:1px solid rgba(255,92,124,0.35);background:rgba(255,92,124,0.06);border-radius:12px;padding:14px;">
                  <div style="font-weight:700;color:var(--danger);font-size:13px;margin-bottom:4px;">Secure Biometric Data Deletion</div>
                  <div class="text-muted" style="font-size:12px;margin-bottom:10px;">
                    Permanently erase all stored facial templates and revoke consent timestamps. Student profiles and historical attendance rows are preserved.
                  </div>
                  <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                    <input id="set-purge-confirm" class="input mono" placeholder="Type DELETE to confirm" style="max-width:210px;" ${!isAdmin ? "disabled" : ""} />
                    <button class="btn btn-danger btn-sm" id="set-purge-bio-btn" ${!isAdmin ? "disabled" : ""}>Delete All Biometric Templates</button>
                  </div>
                </div>
              </div>
            </div>
          ` : ""}

          ${activeTab === "account" ? `
            <div class="card">
              <div class="card-header">
                <div>
                  <div class="card-title">Administrator Profile</div>
                  <div class="card-subtitle">Signed in as <span class="mono text-cyan">${escapeHtml(currentUser.username || "")}</span> · ${escapeHtml(currentUser.role || "")}</div>
                </div>
              </div>
              <div class="grid grid-2" style="margin-bottom:12px;">
                <div class="field"><label>Full Name</label><input id="acc-name" class="input" value="${escapeHtml(currentUser.full_name || "")}" /></div>
                <div class="field"><label>Email Address</label><input id="acc-email" class="input" type="email" value="${escapeHtml(currentUser.email || "")}" /></div>
              </div>
              <div style="display:flex;justify-content:flex-end;">
                <button class="btn btn-primary" id="acc-save-profile">Update Profile</button>
              </div>
            </div>

            <div class="card">
              <div class="card-header"><div class="card-title">Change Password</div></div>
              <div class="grid grid-3" style="margin-bottom:12px;">
                <div class="field"><label>Current Password</label><input id="acc-pw-cur" class="input" type="password" autocomplete="current-password" /></div>
                <div class="field"><label>New Password (min 6)</label><input id="acc-pw-new" class="input" type="password" autocomplete="new-password" /></div>
                <div class="field"><label>Confirm New Password</label><input id="acc-pw-cfm" class="input" type="password" autocomplete="new-password" /></div>
              </div>
              <div style="display:flex;justify-content:flex-end;">
                <button class="btn btn-primary" id="acc-save-pw">Change Password</button>
              </div>
            </div>

            ${isAdmin ? `
              <div class="card">
                <div class="card-header">
                  <div>
                    <div class="card-title">${ICONS.students} Staff Account Management</div>
                    <div class="card-subtitle">Create or remove Administrator and Faculty Staff login accounts.</div>
                  </div>
                </div>
                <div class="table-wrap" style="margin-bottom:14px;">
                  <table class="table">
                    <thead><tr><th>Username</th><th>Name</th><th>Role</th><th>Last Login</th><th></th></tr></thead>
                    <tbody>
                      ${staffUsers.map((u) => `
                        <tr>
                          <td class="mono text-cyan">${escapeHtml(u.username)}</td>
                          <td><strong>${escapeHtml(u.full_name)}</strong><div class="text-muted" style="font-size:11px;">${escapeHtml(u.email || "")}</div></td>
                          <td><span class="badge ${u.role === "Administrator" ? "badge-violet" : "badge-blue"}">${escapeHtml(u.role)}</span></td>
                          <td class="text-muted" style="font-size:11.5px;">${u.last_login ? formatDateTime(u.last_login) : "Never"}</td>
                          <td style="text-align:right;">
                            ${u.id !== currentUser.id
                              ? `<button class="btn btn-danger btn-sm" data-del-user="${u.id}" data-uname="${escapeHtml(u.username)}">Remove</button>`
                              : `<span class="text-dim" style="font-size:11px;">Current</span>`}
                          </td>
                        </tr>
                      `).join("")}
                    </tbody>
                  </table>
                </div>

                <div style="border-top:1px solid var(--border);padding-top:12px;">
                  <div style="font-weight:700;font-size:12.5px;margin-bottom:8px;">Add New Account</div>
                  <div class="grid grid-2" style="margin-bottom:10px;">
                    <input id="nu-user" class="input mono" placeholder="Username (e.g. faculty1)" />
                    <input id="nu-name" class="input" placeholder="Full Name" />
                    <input id="nu-email" class="input" type="email" placeholder="Email Address" />
                    <select id="nu-role" class="select">
                      <option value="Faculty Staff">Faculty Staff</option>
                      <option value="Administrator">Administrator</option>
                    </select>
                    <input id="nu-pass" class="input" type="password" placeholder="Temporary password (min 6)" style="grid-column:1 / -1;" />
                  </div>
                  <div style="display:flex;justify-content:flex-end;">
                    <button class="btn btn-success btn-sm" id="nu-create-btn">Create Account</button>
                  </div>
                </div>
              </div>
            ` : ""}
          ` : ""}
        </div>

        <div style="display:flex;flex-direction:column;gap:16px;">
          <div class="card">
            <div class="card-header" style="margin-bottom:10px;">
              <div>
                <div class="card-title">Active Recognition Model</div>
                <div class="card-subtitle">Read-only runtime status</div>
              </div>
              <span class="badge ${modelStatus.ready ? "badge-success" : "badge-danger"}">${modelStatus.ready ? "ONLINE" : "ERROR"}</span>
            </div>
            <div class="health-item"><div class="health-name">Detector</div><span class="mono text-cyan" style="font-size:11px;">${escapeHtml(modelStatus.detector)}</span></div>
            <div class="health-item"><div class="health-name">Recognizer</div><span class="mono text-violet" style="font-size:11px;">${escapeHtml(modelStatus.recognizer)}</span></div>
            <div class="health-item"><div class="health-name">OpenCV Version</div><span class="mono">${escapeHtml(modelStatus.opencv_version || "Not Installed")}</span></div>
            <div class="health-item"><div class="health-name">Embedding Vector</div><span class="mono">${modelStatus.embedding_dim}-D L2-normalized</span></div>
            <div class="health-item"><div class="health-name">Active Templates</div><span class="mono text-success">${modelStatus.active_sface_templates} (${modelStatus.active_sface_students} students)</span></div>
            <div class="health-item"><div class="health-name">Official Thresholds</div><span class="mono">cos ≥ ${modelStatus.official_cosine_threshold} · L2 ≤ ${modelStatus.official_l2_threshold}</span></div>
            ${modelStatus.error ? `<div class="auth-status error" style="margin-top:10px;font-size:12px;">${escapeHtml(modelStatus.error)}</div>` : ""}
          </div>
        </div>
      </div>
    `;

    // Tabs
    container.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.onclick = () => { activeTab = btn.dataset.tab; render(); };
    });

    // Institution tab handlers
    if (activeTab === "institution") {
      container.querySelector("#set-dept-add").onclick = () => {
        const inp = container.querySelector("#set-dept-input");
        const val = inp.value.trim();
        if (!val) return;
        if (departments.some((d) => d.toLowerCase() === val.toLowerCase())) {
          showToast("Department already exists.", "warning");
          return;
        }
        departments.push(val);
        inp.value = "";
        container.querySelector("#set-dept-list").innerHTML = renderDepartmentsList();
        bindDeptRemove();
      };
      const bindDeptRemove = () => {
        container.querySelectorAll("[data-rm-dept]").forEach((b) => {
          b.onclick = () => {
            if (departments.length <= 1) {
              showToast("At least one department is required.", "warning");
              return;
            }
            departments.splice(Number(b.dataset.rmDept), 1);
            container.querySelector("#set-dept-list").innerHTML = renderDepartmentsList();
            bindDeptRemove();
          };
        });
      };
      bindDeptRemove();

      container.querySelector("#set-save-inst").onclick = async () => {
        const payload = {
          institution_name: container.querySelector("#set-inst-name").value.trim(),
          academic_year: container.querySelector("#set-acad-year").value.trim(),
          semester: container.querySelector("#set-semester").value,
          departments: [...departments],
        };
        try {
          const res = await api("/api/settings", { method: "PUT", body: { updates: payload } });
          Object.assign(settings, res.settings);
          showToast("Institution settings saved.", "success");
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    }

    // Campus Location tab handlers
    if (activeTab === "location") {
      const refBtn = container.querySelector("#loc-refresh-outcomes");
      if (refBtn) {
        refBtn.onclick = async () => {
          try {
            outcomes = await api("/api/admin/verification-outcomes");
            render();
          } catch (err) {
            showToast(err.message, "error");
          }
        };
      }
    }

    if (activeTab === "location" && isAdmin) {
      const useBtn = container.querySelector("#loc-use-current");
      if (useBtn) {
        useBtn.onclick = () => {
          if (!navigator.geolocation) {
            showToast("Geolocation is not supported by this browser.", "error");
            return;
          }
          useBtn.disabled = true;
          useBtn.textContent = "Reading GPS...";
          navigator.geolocation.getCurrentPosition(
            (pos) => {
              container.querySelector("#loc-lat").value = pos.coords.latitude;
              container.querySelector("#loc-lon").value = pos.coords.longitude;
              showToast(`Current GPS captured (±${Math.round(pos.coords.accuracy)} m). Click Save Campus Location to update.`, "success");
              useBtn.disabled = false;
              useBtn.innerHTML = `${ICONS.live} Capture Admin Device GPS`;
            },
            (err) => {
              showToast(err.message || "Unable to read GPS location.", "error");
              useBtn.disabled = false;
              useBtn.innerHTML = `${ICONS.live} Capture Admin Device GPS`;
            },
            { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 }
          );
        };
      }

      container.querySelector("#loc-save-btn").onclick = async () => {
        const latStr = container.querySelector("#loc-lat").value.trim();
        const lonStr = container.querySelector("#loc-lon").value.trim();
        const payload = {
          institution_name: container.querySelector("#loc-name").value.trim(),
          campus_latitude: latStr === "" ? null : Number(latStr),
          campus_longitude: lonStr === "" ? null : Number(lonStr),
          geofence_radius_m: Number(container.querySelector("#loc-radius").value),
          max_gps_accuracy_m: Number(container.querySelector("#loc-acc").value),
          location_timeout_sec: Number(container.querySelector("#loc-timeout").value),
          require_geofence: container.querySelector("#loc-req").checked,
        };
        try {
          const updated = await api("/api/admin/campus-location", { method: "PUT", body: payload });
          Object.assign(campusCfg, updated);
          Object.assign(settings, updated);
          showToast("Campus location & geofence saved.", "success");
          render();
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    }

    // Recognition tab handlers
    if (activeTab === "recognition") {
      container.querySelector("#set-thr").oninput = (e) => {
        container.querySelector("#set-thr-val").textContent = Number(e.target.value).toFixed(2);
      };
      container.querySelector("#set-save-rec").onclick = async () => {
        const payload = {
          similarity_threshold: Number(container.querySelector("#set-thr").value),
          preferred_camera_id: container.querySelector("#set-cam-id").value,
          recognition_timeout_sec: Number(container.querySelector("#set-timeout").value),
          duplicate_cooldown_minutes: Number(container.querySelector("#set-cool").value),
          auto_mark_attendance: container.querySelector("#set-auto").checked,
          liveness_check_enabled: container.querySelector("#set-live").checked,
          require_enrollment_approval: container.querySelector("#set-req-approval").checked,
          enforce_late_cutoff: container.querySelector("#set-late-en").checked,
          late_cutoff_time: container.querySelector("#set-late-time").value || "09:20",
          allow_upload_attendance: container.querySelector("#set-upload-att").checked,
        };
        try {
          const res = await api("/api/settings", { method: "PUT", body: { updates: payload } });
          Object.assign(settings, res.settings);
          showToast("Recognition settings saved.", "success");
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    }

    // Privacy & Data handlers
    if (activeTab === "privacy") {
      container.querySelector("#set-save-priv").onclick = async () => {
        const payload = {
          retention_days: Number(container.querySelector("#set-retention").value),
          allow_alternative_attendance: container.querySelector("#set-alt").checked,
        };
        try {
          const res = await api("/api/settings", { method: "PUT", body: { updates: payload } });
          Object.assign(settings, res.settings);
          showToast("Privacy & retention settings saved.", "success");
        } catch (err) {
          showToast(err.message, "error");
        }
      };
      container.querySelector("#set-open-consent").onclick = () => navigate("privacy");

      container.querySelector("#set-backup-btn").onclick = async () => {
        try {
          const token = getToken();
          const resp = await fetch("/api/admin/backup", {
            headers: token ? { Authorization: `Bearer ${token}` } : {},
          });
          if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || "Backup download failed.");
          }
          const blob = await resp.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = `face_matrix_backup_${new Date().toISOString().slice(0, 10)}.db`;
          a.click();
          URL.revokeObjectURL(url);
          showToast("Database backup downloaded.", "success");
        } catch (err) {
          showToast(err.message, "error");
        }
      };

      container.querySelector("#set-purge-logs-btn").onclick = async () => {
        if (!confirm(`Delete attendance and recognition logs older than ${settings.retention_days} days?`)) return;
        try {
          const res = await api("/api/admin/data/purge-old-logs", { method: "POST" });
          showToast(`Removed ${res.attendance_deleted} attendance & ${res.recognition_logs_deleted} recognition logs.`, "success");
        } catch (err) {
          showToast(err.message, "error");
        }
      };

      container.querySelector("#set-purge-bio-btn").onclick = async () => {
        const confirmText = container.querySelector("#set-purge-confirm").value.trim();
        if (confirmText !== "DELETE") {
          showToast("Type DELETE exactly to confirm biometric template deletion.", "warning");
          return;
        }
        try {
          const res = await api("/api/admin/data/purge-biometrics", {
            method: "POST",
            body: { confirm_text: confirmText },
          });
          modelStatus.active_sface_templates = 0;
          modelStatus.active_sface_students = 0;
          showToast(`Permanently deleted ${res.templates_deleted} biometric templates.`, "success");
          render();
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    }

    // Account tab handlers
    if (activeTab === "account") {
      container.querySelector("#acc-save-profile").onclick = async () => {
        try {
          const res = await api("/api/account/profile", {
            method: "PUT",
            body: {
              full_name: container.querySelector("#acc-name").value.trim(),
              email: container.querySelector("#acc-email").value.trim(),
            },
          });
          Object.assign(currentUser, res.user);
          localStorage.setItem("fm_user", JSON.stringify(currentUser));
          const topName = document.querySelector(".admin-meta strong");
          if (topName) topName.textContent = currentUser.full_name;
          showToast("Profile updated.", "success");
        } catch (err) {
          showToast(err.message, "error");
        }
      };

      container.querySelector("#acc-save-pw").onclick = async () => {
        const cur = container.querySelector("#acc-pw-cur").value;
        const nw = container.querySelector("#acc-pw-new").value;
        const cfm = container.querySelector("#acc-pw-cfm").value;
        if (!cur || !nw) {
          showToast("Fill in current and new password.", "warning");
          return;
        }
        if (nw !== cfm) {
          showToast("New passwords do not match.", "warning");
          return;
        }
        try {
          await api("/api/account/change-password", {
            method: "POST",
            body: { current_password: cur, new_password: nw },
          });
          container.querySelector("#acc-pw-cur").value = "";
          container.querySelector("#acc-pw-new").value = "";
          container.querySelector("#acc-pw-cfm").value = "";
          showToast("Password changed successfully.", "success");
        } catch (err) {
          showToast(err.message, "error");
        }
      };

      if (isAdmin) {
        container.querySelector("#nu-create-btn").onclick = async () => {
          const body = {
            username: container.querySelector("#nu-user").value.trim(),
            full_name: container.querySelector("#nu-name").value.trim(),
            email: container.querySelector("#nu-email").value.trim(),
            role: container.querySelector("#nu-role").value,
            password: container.querySelector("#nu-pass").value,
          };
          if (!body.username || !body.full_name || body.password.length < 6) {
            showToast("Provide username, full name, and a password (min 6 chars).", "warning");
            return;
          }
          try {
            const res = await api("/api/admin/users", { method: "POST", body });
            staffUsers.push(res.user);
            showToast(`Account '${res.user.username}' created.`, "success");
            render();
          } catch (err) {
            showToast(err.message, "error");
          }
        };

        container.querySelectorAll("[data-del-user]").forEach((btn) => {
          btn.onclick = async () => {
            if (!confirm(`Delete account '${btn.dataset.uname}'?`)) return;
            try {
              await api(`/api/admin/users/${btn.dataset.delUser}`, { method: "DELETE" });
              staffUsers = staffUsers.filter((u) => u.id !== Number(btn.dataset.delUser));
              showToast(`Account '${btn.dataset.uname}' deleted.`, "success");
              render();
            } catch (err) {
              showToast(err.message, "error");
            }
          };
        });
      }
    }
  }

  render();
}
