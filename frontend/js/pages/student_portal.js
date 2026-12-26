// Student Self-Service Portal — Dashboard, Self-Enrollment, Attendance, Reports & Profile
import { api, downloadCSV, escapeHtml, formatTime, getToken, showToast } from "../api.js";
import { BiometricCamera } from "../camera.js";
import { ICONS } from "../icons.js";

const ALLOWED_MIME = ["image/jpeg", "image/png", "image/webp", "image/bmp"];

const GUIDED_ANGLES = [
  { step: 1, title: "Front View", hint: "Look straight into the camera with neutral expression." },
  { step: 2, title: "Slight Left", hint: "Turn your head gently ~15° to the left." },
  { step: 3, title: "Slight Right", hint: "Turn your head gently ~15° to the right." },
];

function enrollmentBadge(status) {
  if (status === "Enrolled") return `<span class="badge badge-success">Enrolled</span>`;
  if (status === "Enrollment Pending") return `<span class="badge badge-warning">Enrollment Pending</span>`;
  if (status === "Re-enrollment Required") return `<span class="badge badge-danger">Re-enrollment Required</span>`;
  return `<span class="badge badge-blue">Not Enrolled</span>`;
}

export async function renderStudentDashboard(container, navigate) {
  container.innerHTML = `<div class="loading-center"><span class="spinner"></span><span>Loading your student dashboard...</span></div>`;
  const data = await api("/api/student-portal/me");
  const st = data.student;
  const s = data.summary;
  const bio = data.biometric;
  const geo = data.geofence || {};
  const status = bio.enrollment_status || "Not Enrolled";
  const geoBadge = !geo.required
    ? `<span class="badge badge-blue">Geofence Off</span>`
    : geo.configured
      ? `<span class="badge badge-success">Active (${Math.round(geo.radius_m || 100)} m)</span>`
      : `<span class="badge badge-warning">Location Not Set</span>`;

  container.innerHTML = `
    <div class="welcome-banner">
      <div>
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;flex-wrap:wrap;">
          <span class="badge badge-violet">STUDENT DASHBOARD</span>
          ${enrollmentBadge(status)}
        </div>
        <h1>Welcome, <span class="grad-text">${escapeHtml(st.full_name)}</span></h1>
        <p class="mono" style="font-size:12.5px;">${escapeHtml(st.roll_number)} · ${escapeHtml(st.department)} · ${escapeHtml(st.academic_year)} Sec ${escapeHtml(st.section)}</p>
      </div>
      <div class="toolbar-group">
        ${status === "Enrolled"
          ? `<button class="btn btn-primary" data-snav="student_scan">${ICONS.scan} Mark Attendance</button>`
          : `<button class="btn btn-primary" data-snav="student_face">${ICONS.camera} ${status === "Re-enrollment Required" ? "Re-enroll My Face" : "Enroll My Face"}</button>`}
      </div>
    </div>

    ${status === "Not Enrolled" ? `
      <div class="auth-status" style="margin-bottom:18px;border-color:rgba(38,117,245,0.32);background:var(--blue-soft);color:var(--blue);">
        ${ICONS.camera}
        <span>Your face is not enrolled yet. Open <strong>My Face Enrollment</strong> to capture 3 guided angles with your webcam.</span>
      </div>
    ` : status === "Enrollment Pending" ? `
      <div class="auth-status" style="margin-bottom:18px;border-color:rgba(255,181,71,0.45);background:var(--warning-soft);color:var(--warning-dark);">
        ${ICONS.alert}
        <span>Your face enrollment has been submitted and is <strong>pending administrator approval</strong>. You can mark attendance once approved.</span>
      </div>
    ` : status === "Re-enrollment Required" ? `
      <div class="auth-status error" style="margin-bottom:18px;">
        ${ICONS.alert}
        <span><strong>Re-enrollment Required:</strong> ${escapeHtml(bio.enrollment_note || "An administrator requested fresh face samples.")} Open <strong>My Face Enrollment</strong> to update your profile.</span>
      </div>
    ` : ""}

    <div class="grid grid-4" style="margin-bottom:18px;">
      <div class="card kpi-card" style="--kpi-accent:#2675F5;">
        <div class="kpi-value" style="font-size:22px;">${escapeHtml(s.today_status)}</div>
        <div class="kpi-label">Today's Status</div>
      </div>
      <div class="card kpi-card" style="--kpi-accent:#16BD85;">
        <div class="kpi-value text-success">${s.present_days}</div>
        <div class="kpi-label">Present Days</div>
      </div>
      <div class="card kpi-card" style="--kpi-accent:#FFB547;">
        <div class="kpi-value text-warning">${s.late_days}</div>
        <div class="kpi-label">Late Days</div>
      </div>
      <div class="card kpi-card" style="--kpi-accent:#8055F5;">
        <div class="kpi-value">${s.attendance_rate}%</div>
        <div class="kpi-label">Attendance Rate</div>
      </div>
    </div>

    <div class="grid grid-sidebar-split">
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">${ICONS.history} Recent Attendance</div>
            <div class="card-subtitle">Your latest day-wise attendance records</div>
          </div>
          <button class="btn btn-sm" data-snav="student_history">Open My Reports</button>
        </div>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Date</th><th>Time</th><th>Status</th><th>Method</th><th>Confidence</th></tr></thead>
            <tbody>
              ${data.attendance.slice(0, 8).map((a) => `
                <tr>
                  <td class="mono">${escapeHtml(a.attendance_date)}</td>
                  <td class="mono text-muted" style="font-size:12px;">${a.timestamp ? formatTime(a.timestamp) : "—"}</td>
                  <td><span class="badge ${a.status === "Present" ? "badge-success" : a.status === "Late" ? "badge-warning" : "badge-danger"}">${escapeHtml(a.status)}</span></td>
                  <td style="font-size:12px;">${escapeHtml(a.method || "—")}</td>
                  <td class="mono text-cyan">${a.confidence != null ? `${a.confidence}%` : "—"}</td>
                </tr>
              `).join("") || `<tr><td colspan="5" class="text-muted">No attendance sessions recorded yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><div class="card-title">${ICONS.shield} Verification Status</div></div>
        <div style="display:flex;align-items:center;gap:12px;margin-bottom:14px;">
          ${st.thumbnail_b64
            ? `<img src="${st.thumbnail_b64}" style="width:62px;height:62px;border-radius:14px;object-fit:cover;border:2px solid var(--blue);" />`
            : `<div class="avatar" style="width:54px;height:54px;font-size:18px;">${escapeHtml(st.full_name.slice(0, 2).toUpperCase())}</div>`}
          <div>
            <div style="font-weight:800;font-size:15px;">${escapeHtml(st.full_name)}</div>
            <div class="mono text-blue" style="font-size:12px;">${escapeHtml(st.roll_number)}</div>
          </div>
        </div>
        <div class="health-item">
          <div><div class="health-name">Campus Geofence</div><div class="health-desc">${geo.configured ? `Radius ${Math.round(geo.radius_m || 100)} m · Max GPS ±${Math.round(geo.max_accuracy_m || 50)} m` : "Ask administrator to configure college location in Settings."}</div></div>
          ${geoBadge}
        </div>
        <div class="health-item"><div class="health-name">Biometric Verification</div>${enrollmentBadge(status)}</div>
        <div class="health-item"><div class="health-name">Institution</div><span class="text-muted" style="font-size:12px;">${escapeHtml(data.institution.name)}</span></div>
        <div class="health-item"><div class="health-name">Stored Samples</div><span class="mono">${bio.sface_template_count || 0} SFace template(s)</span></div>
      </div>
    </div>
  `;

  container.querySelectorAll("[data-snav]").forEach((b) => {
    b.onclick = () => navigate(b.dataset.snav);
  });
}

export async function renderStudentFace(container, navigate, registerCleanup) {
  let cam = null;
  let camStatus = "stopped";
  let consentChecked = false;
  let samples = []; // { dataUrl, preview, source, angle }
  registerCleanup(() => { if (cam) cam.stop(); });

  const data = await api("/api/student-portal/me");
  const st = data.student;
  const bio = data.biometric;
  const ms = data.model_status;
  const currentStatus = bio.enrollment_status || "Not Enrolled";
  if (st.consent_given && currentStatus !== "Not Enrolled") {
    consentChecked = true;
  }

  function render() {
    const pct = Math.min(100, Math.round((samples.length / 3) * 100));
    const nextAngle = GUIDED_ANGLES[Math.min(samples.length, GUIDED_ANGLES.length - 1)];

    container.innerHTML = `
      <div class="card" style="margin-bottom:18px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
          <div>
            <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;">
              <strong style="font-size:16px;">My Face Enrollment</strong>
              ${enrollmentBadge(currentStatus)}
            </div>
            <div class="text-muted" style="font-size:12.5px;">
              Securely linked to your authenticated account (<span class="mono">${escapeHtml(st.roll_number)}</span>). You cannot enroll under another student's ID.
            </div>
          </div>
          <span class="mono text-blue" style="font-weight:800;font-size:16px;">${pct}%</span>
        </div>
        <div class="progress-track" style="margin-top:12px;"><div class="progress-fill" style="width:${pct}%"></div></div>
      </div>

      ${!ms.ready ? `<div class="auth-status error" style="margin-bottom:16px;">${ICONS.xCircle} <span>Recognition model unavailable: ${escapeHtml(ms.error || "")}</span></div>` : ""}

      <div class="consent-box" style="margin-bottom:18px;">
        <div style="font-weight:800;color:#0F996B;margin-bottom:4px;">Informed Biometric Consent</div>
        <p class="text-muted" style="font-size:12.5px;margin:0 0 10px;">
          Your facial images are processed locally using OpenCV YuNet + SFace ONNX models to store mathematical
          embeddings solely under your student ID (${escapeHtml(st.roll_number)}). Zero images leave this server, and you can delete your templates anytime in <strong>My Profile</strong>.
        </p>
        <label class="checkbox" style="display:flex;color:var(--text);">
          <input type="checkbox" id="sf-consent" ${consentChecked ? "checked" : ""} />
          <span>I give informed consent to capture and store my biometric face template for attendance verification.</span>
        </label>
      </div>

      <div class="grid grid-sidebar-split">
        <div class="card card-glow">
          <div class="card-header">
            <div>
              <div class="card-title">${ICONS.camera} Guided Live Capture — ${escapeHtml(nextAngle.title)}</div>
              <div class="card-subtitle">${samples.length >= 3 ? "All 3 recommended angles captured! You can submit your enrollment now." : escapeHtml(nextAngle.hint)}</div>
            </div>
            <span class="badge ${camStatus === "webcam" ? "badge-success" : "badge-warning"}" id="sf-badge">${camStatus === "webcam" ? "LIVE WEBCAM" : "CAMERA IDLE"}</span>
          </div>

          <div class="camera-stage" style="position:relative;">
            <video id="sf-video" playsinline muted style="display:none;width:100%;height:100%;object-fit:cover;"></video>
            <canvas id="sf-overlay" style="display:none;position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4;"></canvas>
            <div id="sf-idle" style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:var(--text-secondary);z-index:2;text-align:center;padding:24px;">
              <div style="opacity:0.5;">${ICONS.camera.replace("<svg ", `<svg width="42" height="42" `)}</div>
              <div style="font-size:13px;">${consentChecked ? "Click <strong>Start Camera</strong> to begin capturing your face." : "Accept informed consent above to unlock the camera."}</div>
            </div>
            <div class="scan-corner tl"></div><div class="scan-corner tr"></div>
            <div class="scan-corner bl"></div><div class="scan-corner br"></div>
            <div class="cam-hud-top" style="z-index:5;">
              <span class="hud-chip">ANGLE ${Math.min(samples.length + 1, 3)} / 3 · ${escapeHtml(nextAngle.title).toUpperCase()}</span>
              <span class="hud-chip">${samples.length} CAPTURED</span>
            </div>
            <div class="cam-hud-bottom" style="z-index:5;">
              <span class="hud-chip" id="sf-hud">Awaiting camera start</span>
            </div>
          </div>

          <div class="toolbar" style="margin-top:14px;margin-bottom:0;">
            <div class="toolbar-group">
              <button class="btn btn-primary" id="sf-start" ${!consentChecked || !ms.ready ? "disabled" : ""}>${ICONS.camera} Start Camera</button>
              <button class="btn" id="sf-stop" ${camStatus !== "webcam" ? "disabled" : ""}>Stop Camera</button>
              <button class="btn btn-success" id="sf-capture" ${!consentChecked || camStatus !== "webcam" ? "disabled" : ""}>Capture Sample</button>
              <label class="btn" style="cursor:${consentChecked && ms.ready ? "pointer" : "not-allowed"};opacity:${consentChecked && ms.ready ? "1" : "0.5"};">${ICONS.upload} Upload Photo<input type="file" id="sf-upload" accept="image/jpeg,image/png,image/webp,image/bmp" hidden ${!consentChecked || !ms.ready ? "disabled" : ""} /></label>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><div class="card-title">Guided Angles &amp; Samples</div></div>
          <div style="display:flex;flex-direction:column;gap:8px;margin-bottom:14px;">
            ${GUIDED_ANGLES.map((a, idx) => `
              <div class="health-item" style="margin:0;${samples[idx] ? "border-color:rgba(22,189,133,0.45);background:#F2FDF9;" : idx === samples.length ? "border-color:var(--blue);background:#F2F7FF;" : ""}">
                <div>
                  <div class="health-name">${samples[idx] ? "✓ " : `${a.step}. `}${escapeHtml(a.title)}</div>
                  <div class="health-desc">${escapeHtml(a.hint)}</div>
                </div>
                <span class="badge ${samples[idx] ? "badge-success" : "badge-blue"}">${samples[idx] ? `Q ${samples[idx].preview.quality.quality_score}` : "Pending"}</span>
              </div>
            `).join("")}
          </div>

          <div class="sample-strip" style="margin-bottom:16px;">
            ${samples.map((s, i) => `
              <div class="sample-thumb">
                <img src="${s.preview.thumbnail_b64}" alt="Sample ${i + 1}" />
                <button data-rm="${i}" title="Remove">✕</button>
              </div>
            `).join("") || `<div class="text-dim" style="font-size:12px;">No samples captured yet. Capture 3 natural angles for best recognition accuracy.</div>`}
          </div>

          <div id="sf-submit-msg"></div>
          <button class="btn btn-primary btn-lg" id="sf-save" style="width:100%;" ${!consentChecked || samples.length === 0 ? "disabled" : ""}>
            Submit Enrollment (${samples.length} Sample${samples.length === 1 ? "" : "s"})
          </button>
        </div>
      </div>
    `;

    container.querySelector("#sf-consent").onchange = (e) => {
      consentChecked = e.target.checked;
      if (!consentChecked && cam) { cam.stop(); camStatus = "stopped"; }
      render();
    };

    const video = container.querySelector("#sf-video");
    const overlay = container.querySelector("#sf-overlay");
    const idle = container.querySelector("#sf-idle");
    const badge = container.querySelector("#sf-badge");
    const hud = container.querySelector("#sf-hud");
    const stopBtn = container.querySelector("#sf-stop");
    const capBtn = container.querySelector("#sf-capture");
    cam = new BiometricCamera(video, overlay);

    const startLive = async () => {
      if (!consentChecked) {
        showToast("Please accept informed biometric consent first.", "warning");
        return;
      }
      try {
        camStatus = await cam.startWebcam(data.camera_id || "");
        idle.style.display = "none";
        badge.textContent = "LIVE WEBCAM";
        badge.className = "badge badge-success";
        stopBtn.disabled = false;
        capBtn.disabled = false;
        hud.textContent = "Webcam ready — align face";
        cam.startDetectionLoop(
          (frame) => api("/api/biometrics/detect", { method: "POST", body: { image_b64: frame } }),
          (det) => {
            if (!det) return;
            hud.textContent =
              det.face_count === 0 ? "No face detected — face the camera" :
              det.face_count === 1 ? `Face aligned (${Math.round(det.faces[0].score * 100)}%) — click Capture` :
              `${det.face_count} faces detected — keep only yourself in frame`;
          },
          800
        );
      } catch (err) {
        camStatus = "stopped";
        showToast(err.message, "error");
        hud.textContent = err.message;
      }
    };

    container.querySelector("#sf-start").onclick = startLive;
    stopBtn.onclick = () => {
      cam.stop();
      camStatus = "stopped";
      idle.style.display = "flex";
      badge.textContent = "CAMERA IDLE";
      badge.className = "badge badge-warning";
      stopBtn.disabled = true;
      capBtn.disabled = true;
      hud.textContent = "Camera stopped";
    };

    const addSample = async (dataUrl, source) => {
      try {
        const preview = await api("/api/biometrics/preview", { method: "POST", body: { image_b64: dataUrl } });
        samples.push({ dataUrl, preview, source, angle: nextAngle.title });
        showToast(`Sample ${samples.length} validated (Quality ${preview.quality.quality_score}).`, "success");
        const wasOn = camStatus === "webcam";
        render();
        if (wasOn) container.querySelector("#sf-start")?.click();
      } catch (err) {
        showToast(err.message, "error");
      }
    };

    capBtn.onclick = () => {
      const f = cam.captureFrameDataURL(640);
      if (!f) { showToast("Start your webcam first.", "warning"); return; }
      addSample(f, "webcam");
    };

    container.querySelector("#sf-upload").onchange = (e) => {
      const file = e.target.files?.[0];
      e.target.value = "";
      if (!file || !ALLOWED_MIME.includes(file.type)) {
        showToast("Upload a valid JPEG, PNG, WEBP, or BMP photo.", "error");
        return;
      }
      const reader = new FileReader();
      reader.onload = () => addSample(reader.result, "image-upload");
      reader.readAsDataURL(file);
    };

    container.querySelectorAll("[data-rm]").forEach((b) => {
      b.onclick = () => {
        samples.splice(Number(b.dataset.rm), 1);
        const wasOn = camStatus === "webcam";
        render();
        if (wasOn) container.querySelector("#sf-start")?.click();
      };
    });

    container.querySelector("#sf-save").onclick = async (e) => {
      e.target.disabled = true;
      e.target.innerHTML = `<span class="spinner"></span> Submitting Enrollment...`;
      const msgBox = container.querySelector("#sf-submit-msg");
      try {
        // Notice: student_id is NEVER sent from the frontend — strictly derived from auth token.
        const out = await api("/api/student-portal/enroll-face", {
          method: "POST",
          body: {
            samples_b64: samples.map((s) => s.dataUrl),
            consent_given: consentChecked,
            source: samples.every((s) => s.source === "webcam") ? "webcam" : "image-upload",
          },
        });
        showToast(out.message || "Enrollment submitted!", "success");
        navigate("student_dashboard");
      } catch (err) {
        if (msgBox) {
          msgBox.innerHTML = `<div class="auth-status error" style="margin:0 0 12px;">${ICONS.xCircle} <span>${escapeHtml(err.message)}</span></div>`;
        }
        showToast(err.message, "error");
        e.target.disabled = false;
        e.target.textContent = `Submit Enrollment (${samples.length} Sample${samples.length === 1 ? "" : "s"})`;
      }
    };
  }

  render();
}

export async function renderStudentScan(container, navigate, registerCleanup) {
  let cam = null;
  let isScanning = false;
  let completed = false;
  let lastCoords = null; // In memory only — never stored to localStorage or server location history
  let challengeToken = null; // Short-lived single-use server token issued by POST /api/location/verify

  const stopAll = () => {
    if (cam) cam.stop();
  };
  registerCleanup(stopAll);

  const data = await api("/api/student-portal/me");
  const st = data.student;
  const bio = data.biometric;
  const ms = data.model_status;
  const geoCfg = data.geofence || { required: true, configured: true, radius_meters: 100, max_gps_accuracy: 50, location_timeout_sec: 15 };
  const radiusDisplay = Math.round(geoCfg.radius_meters ?? geoCfg.radius_m ?? 100);
  const maxAccDisplay = Math.round(geoCfg.max_gps_accuracy ?? geoCfg.max_accuracy_m ?? 50);
  const status = bio.enrollment_status || "Not Enrolled";
  const bioReady = ms.ready && status === "Enrolled" && bio.has_sface_template;
  const timeoutMs = Math.max(5, Number(data.recognition_timeout_sec || 15)) * 1000;
  const gpsTimeoutMs = Math.max(5, Number(geoCfg.location_timeout_sec || 15)) * 1000;

  container.innerHTML = `
    <div class="card" id="gps-status-card" style="margin-bottom:18px;border-color:rgba(38,117,245,0.32);">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
        <div style="display:flex;align-items:center;gap:12px;">
          <div class="kpi-icon" style="color:var(--blue);background:var(--blue-soft);">${ICONS.live}</div>
          <div>
            <div style="font-weight:800;font-size:15px;" id="gps-status-title">Ready to verify campus location</div>
            <div class="text-muted" style="font-size:12.5px;" id="gps-status-sub">Click "Verify Location &amp; Mark Attendance" to check your distance from campus and start face recognition.</div>
          </div>
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span class="badge badge-blue" id="gps-status-badge">READY</span>
          <button class="btn btn-primary" id="gps-verify-btn">${ICONS.live} Verify Location &amp; Mark Attendance</button>
          <button class="btn btn-sm" id="gps-retry-btn" style="display:none;">${ICONS.refresh} Retry</button>
        </div>
      </div>

      <div class="grid grid-3" style="margin-top:14px;">
        <div style="padding:10px 12px;border-radius:11px;background:var(--bg-soft);border:1px solid var(--border);">
          <div style="font-size:11px;color:var(--text-muted);font-weight:700;text-transform:uppercase;">Distance from College</div>
          <div class="mono" style="font-size:16px;font-weight:800;" id="gps-dist-val">—</div>
        </div>
        <div style="padding:10px 12px;border-radius:11px;background:var(--bg-soft);border:1px solid var(--border);">
          <div style="font-size:11px;color:var(--text-muted);font-weight:700;text-transform:uppercase;">GPS Accuracy</div>
          <div class="mono" style="font-size:16px;font-weight:800;" id="gps-acc-val">—</div>
        </div>
        <div style="padding:10px 12px;border-radius:11px;background:var(--bg-soft);border:1px solid var(--border);">
          <div style="font-size:11px;color:var(--text-muted);font-weight:700;text-transform:uppercase;">Campus Geofence</div>
          <div class="mono" style="font-size:16px;font-weight:800;">${geoCfg.required ? `${radiusDisplay} m (≤ ±${maxAccDisplay} m)` : "Disabled"}</div>
        </div>
      </div>
    </div>

    ${status !== "Enrolled" ? `
      <div class="auth-status ${status === "Re-enrollment Required" ? "error" : ""}" style="margin-bottom:16px;${status !== "Re-enrollment Required" ? "border-color:rgba(255,181,71,0.45);background:var(--warning-soft);color:var(--warning-dark);" : ""}">
        ${ICONS.alert}
        <span>
          ${status === "Enrollment Pending"
            ? "Your face enrollment is pending administrator approval."
            : status === "Re-enrollment Required"
              ? `Re-enrollment required before marking attendance. ${escapeHtml(bio.enrollment_note || "")}`
              : "Complete My Face Enrollment first before marking attendance."}
        </span>
        <button class="btn btn-sm btn-primary" id="sp-go-enroll" style="margin-left:auto;">My Face Enrollment</button>
      </div>
    ` : ""}

    <div class="grid grid-recognition">
      <div class="card card-glow">
        <div class="card-header">
          <div>
            <div class="card-title">${ICONS.scan} Live Biometric Verification</div>
            <div class="card-subtitle">Starts only after campus location verification passes (${escapeHtml(st.roll_number)}).</div>
          </div>
          <span class="badge badge-blue" id="sp-cam-badge">WAITING FOR GPS</span>
        </div>

        <div class="camera-stage" style="max-height:440px;position:relative;">
          <video id="sp-video" playsinline muted style="display:none;width:100%;height:100%;object-fit:cover;"></video>
          <canvas id="sp-overlay" style="display:none;position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4;"></canvas>
          <div id="sp-idle" style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:var(--text-secondary);z-index:2;text-align:center;padding:24px;">
            <div style="opacity:0.5;">${ICONS.camera.replace("<svg ", `<svg width="42" height="42" `)}</div>
            <div style="font-size:13px;" id="sp-idle-text">Click "Verify Location &amp; Mark Attendance" above to begin.</div>
          </div>
          <div class="scan-corner tl"></div><div class="scan-corner tr"></div>
          <div class="scan-corner bl"></div><div class="scan-corner br"></div>
          <div class="cam-hud-bottom" style="z-index:5;">
            <span class="hud-chip" id="sp-hud">Waiting to verify location</span>
            <span class="hud-chip" id="sp-state">STEP 1: GPS</span>
          </div>
        </div>

        <div class="toolbar" style="margin-top:14px;margin-bottom:0;justify-content:flex-start;">
          <button class="btn btn-primary" id="sp-retry-btn" style="display:none;">${ICONS.camera} Enable Camera / Retry Face</button>
          <button class="btn" id="sp-stop" style="display:none;">Stop Camera</button>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><div class="card-title">Attendance Result</div>${enrollmentBadge(status)}</div>
        <div id="sp-result" class="loading-center" style="padding:36px 14px;text-align:center;">
          <div class="text-muted" style="font-size:13px;">Today's Status: <strong class="text-blue">${escapeHtml(data.summary.today_status)}</strong><br/>Attendance is saved only after both campus GPS verification and live SFace face recognition succeed.</div>
        </div>
        <div style="margin-top:14px;padding:10px 12px;border-radius:10px;background:var(--bg-soft);border:1px solid var(--border);font-size:11.5px;color:var(--text-muted);line-height:1.5;">
          <strong>Privacy &amp; Consent:</strong> Location and camera permissions are requested only when you click Verify Location &amp; Mark Attendance. No background tracking or permanent raw GPS coordinate storage is performed. Note: browser GPS cannot fully prevent OS-level location spoofing; server-side Haversine validation, reading freshness, single-use challenge tokens, and rate limiting are enforced.
        </div>
      </div>
    </div>
  `;

  const goEnroll = container.querySelector("#sp-go-enroll");
  if (goEnroll) goEnroll.onclick = () => navigate("student_face");

  const gpsCard = container.querySelector("#gps-status-card");
  const gpsTitle = container.querySelector("#gps-status-title");
  const gpsSub = container.querySelector("#gps-status-sub");
  const gpsBadge = container.querySelector("#gps-status-badge");
  const verifyBtn = container.querySelector("#gps-verify-btn");
  const gpsRetryBtn = container.querySelector("#gps-retry-btn");
  const distVal = container.querySelector("#gps-dist-val");
  const accVal = container.querySelector("#gps-acc-val");
  const video = container.querySelector("#sp-video");
  const overlay = container.querySelector("#sp-overlay");
  const idle = container.querySelector("#sp-idle");
  const idleText = container.querySelector("#sp-idle-text");
  const camBadge = container.querySelector("#sp-cam-badge");
  const hud = container.querySelector("#sp-hud");
  const stateChip = container.querySelector("#sp-state");
  const retryBtn = container.querySelector("#sp-retry-btn");
  const stopBtn = container.querySelector("#sp-stop");
  const resBox = container.querySelector("#sp-result");

  cam = new BiometricCamera(video, overlay);

  function setStatus(title, subtitle, badgeText, badgeCls, borderCol) {
    if (gpsTitle) gpsTitle.textContent = title;
    if (gpsSub) gpsSub.textContent = subtitle;
    if (gpsBadge) {
      gpsBadge.textContent = badgeText;
      gpsBadge.className = `badge ${badgeCls}`;
    }
    if (gpsCard && borderCol) gpsCard.style.borderColor = borderCol;
    if (hud) hud.textContent = title;
    if (stateChip) stateChip.textContent = badgeText;
  }

  async function runFaceVerification() {
    if (isScanning || completed || cam.mode !== "webcam") return;
    isScanning = true;
    setStatus("Location verified. Starting face recognition...", "Capturing live camera frames and comparing against your enrolled SFace templates...", "VERIFYING FACE", "badge-cyan", "rgba(18,203,234,0.5)");
    try {
      const frames = await cam.captureBurst(3, 260);
      const token = getToken();
      const ctrl = new AbortController();
      const tid = setTimeout(() => ctrl.abort(), timeoutMs);
      let resp;
      try {
        resp = await fetch("/api/attendance/verify", {
          method: "POST",
          headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
          body: JSON.stringify({
            frames_b64: frames,
            source: "webcam",
            challenge_token: challengeToken,
            latitude: lastCoords ? lastCoords.latitude : null,
            longitude: lastCoords ? lastCoords.longitude : null,
            accuracy_m: lastCoords ? lastCoords.accuracy_m : null,
            timestamp_ms: lastCoords ? lastCoords.timestamp_ms : null,
          }),
          signal: ctrl.signal,
        });
      } finally {
        clearTimeout(tid);
      }
      const out = await resp.json().catch(() => ({}));
      // Challenge token is single-use; clear it after submission
      challengeToken = null;
      resBox.className = "";
      resBox.style.padding = "0";

      if (!resp.ok) {
        if (out.code === "outside_geofence") {
          setStatus("You are outside the campus attendance area.", out.detail || "You are outside the campus attendance area.", "OUTSIDE CAMPUS", "badge-danger", "rgba(244,95,131,0.5)");
          cam.stop();
          gpsRetryBtn.style.display = "inline-flex";
        } else if (out.code === "location_inaccurate") {
          setStatus("GPS accuracy is insufficient. Please retry.", out.detail || "GPS accuracy is insufficient. Please retry.", "LOW ACCURACY", "badge-warning", "rgba(255,181,71,0.5)");
          cam.stop();
          gpsRetryBtn.style.display = "inline-flex";
        } else if (out.code && out.code.startsWith("location_")) {
          setStatus("Location verification failed.", out.detail || "Please retry location verification.", "LOCATION ERROR", "badge-warning", "rgba(255,181,71,0.5)");
          cam.stop();
          gpsRetryBtn.style.display = "inline-flex";
        } else {
          setStatus("Face verification failed.", out.detail || "Please face the camera clearly and retry.", "RETRY", "badge-danger", "rgba(244,95,131,0.45)");
          retryBtn.style.display = "inline-flex";
        }
        resBox.innerHTML = `<div class="auth-status error">${ICONS.xCircle} <span>${escapeHtml(out.detail || "Face verification failed.")}</span></div>`;
        return;
      }

      if (out.matched) {
        completed = true;
        stopAll();
        camBadge.textContent = "FACE RECOGNIZED";
        camBadge.className = "badge badge-success";
        stopBtn.style.display = "none";
        retryBtn.style.display = "none";
        verifyBtn.style.display = "none";
        gpsRetryBtn.style.display = "none";

        const already = Boolean(out.attendance?.already_marked);
        const attMsg = already ? (out.attendance?.message || "Attendance already recorded.") : "Attendance recorded successfully.";
        setStatus("Attendance recorded successfully.", "Face recognized successfully.", "VERIFIED", "badge-success", "rgba(22,189,133,0.55)");
        if (already) {
          setStatus(attMsg, "Face recognized successfully.", "ALREADY RECORDED", "badge-blue", "rgba(38,117,245,0.45)");
        }

        resBox.innerHTML = `
          <div class="auth-status success" style="margin-bottom:12px;">
            ${ICONS.checkCircle}
            <span><strong>Face recognized successfully.</strong> ${escapeHtml(attMsg)}</span>
          </div>
          <div style="padding:12px;border-radius:10px;border:1px solid var(--border);background:var(--bg-soft);font-family:var(--font-mono);font-size:11.5px;line-height:1.7;">
            <div>Campus Location: <strong>Verified${out.location?.distance_m != null ? ` (${Math.round(out.location.distance_m)} m)` : ""}</strong></div>
            <div>Verification Status: <strong>${escapeHtml(out.attendance?.verification_status || "Location & Face Verified")}</strong></div>
            <div>Cosine Similarity: <strong>${out.similarity != null ? out.similarity.toFixed(4) : "—"}</strong> (≥ ${out.threshold_used})</div>
            <div>L2 Distance: <strong>${out.l2_distance != null ? out.l2_distance.toFixed(4) : "—"}</strong> (≤ ${out.l2_threshold_used})</div>
            <div>Liveness: <strong>${out.liveness?.passed ? "PASSED" : "CHECKED"}</strong></div>
          </div>
        `;
        showToast(attMsg, "success");
      } else {
        setStatus("Face verification failed.", out.reason || "Face verification failed.", "NOT RECOGNIZED", "badge-danger", "rgba(244,95,131,0.45)");
        resBox.innerHTML = `<div class="auth-status error">${ICONS.xCircle} <span><strong>Face verification failed.</strong> ${escapeHtml(out.reason || "")}</span></div>`;
        retryBtn.style.display = "inline-flex";
      }
    } catch (err) {
      const msg = err.name === "AbortError" ? "Verification timed out." : err.message;
      setStatus("Face verification failed.", msg, "ERROR", "badge-danger", "rgba(244,95,131,0.45)");
      retryBtn.style.display = "inline-flex";
    } finally {
      isScanning = false;
    }
  }

  async function startFaceCamera() {
    if (!bioReady || completed || cam.mode === "webcam") return;
    retryBtn.style.display = "none";
    setStatus("Location verified. Starting face recognition...", "Requesting camera access for live SFace verification...", "STARTING CAMERA", "badge-cyan", "rgba(18,203,234,0.45)");
    try {
      await cam.startWebcam(data.camera_id || "");
      idle.style.display = "none";
      camBadge.textContent = "LIVE WEBCAM";
      camBadge.className = "badge badge-success";
      stopBtn.style.display = "inline-flex";
      setStatus("Location verified. Starting face recognition...", "Face the camera clearly — verification runs automatically.", "DETECTING FACE", "badge-cyan", "rgba(22,189,133,0.45)");

      cam.startDetectionLoop(
        (frame) => api("/api/biometrics/detect", { method: "POST", body: { image_b64: frame } }),
        (det) => {
          if (isScanning || completed || !det) return;
          if (det.face_count === 1) {
            runFaceVerification();
          } else if (det.face_count === 0) {
            hud.textContent = "Position your face clearly in frame";
          } else {
            hud.textContent = `${det.face_count} faces detected — only one person allowed`;
          }
        },
        900
      );
    } catch (err) {
      camBadge.textContent = "CAMERA REQUIRED";
      camBadge.className = "badge badge-warning";
      idle.style.display = "flex";
      idleText.textContent = "Camera permission required to verify your face.";
      retryBtn.style.display = "inline-flex";
      setStatus("Face verification failed.", err.message || "Allow camera access to complete attendance.", "CAMERA REQUIRED", "badge-warning", "rgba(255,181,71,0.5)");
    }
  }

  async function verifyLocationAndProceed() {
    verifyBtn.disabled = true;
    gpsRetryBtn.style.display = "none";
    retryBtn.style.display = "none";
    lastCoords = null;
    challengeToken = null;

    if (!geoCfg.required) {
      setStatus("Location verified. Starting face recognition...", "GPS geofencing is disabled by administrator settings.", "DISABLED", "badge-blue", "rgba(38,117,245,0.3)");
      verifyBtn.style.display = "none";
      if (bioReady) startFaceCamera();
      verifyBtn.disabled = false;
      return;
    }

    if (!navigator.geolocation) {
      setStatus("GPS unavailable.", "Geolocation is not supported by this browser.", "UNAVAILABLE", "badge-danger", "rgba(244,95,131,0.45)");
      idleText.textContent = "GPS unavailable in this browser.";
      gpsRetryBtn.style.display = "inline-flex";
      verifyBtn.disabled = false;
      return;
    }

    setStatus("Detecting your location...", "Allow browser location access to verify you are inside the campus boundary.", "DETECTING", "badge-cyan", "rgba(18,203,234,0.45)");
    idleText.textContent = "Detecting your location...";

    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const latitude = pos.coords.latitude;
        const longitude = pos.coords.longitude;
        const accuracy_m = pos.coords.accuracy;
        const timestamp_ms = pos.timestamp || Date.now();
        lastCoords = { latitude, longitude, accuracy_m, timestamp_ms };
        if (accVal) accVal.textContent = `±${Math.round(accuracy_m)} m`;

        setStatus("Checking campus location...", `GPS accuracy ±${Math.round(accuracy_m)} m — calculating distance on the server...`, "CHECKING", "badge-cyan", "rgba(18,203,234,0.45)");

        try {
          const geo = await api("/api/location/verify", {
            method: "POST",
            body: { latitude, longitude, accuracy_m, timestamp_ms },
          });
          if (distVal) distVal.textContent = geo.distance_m != null ? `${Math.round(geo.distance_m)} m` : "—";
          if (accVal) accVal.textContent = geo.accuracy_m != null ? `±${Math.round(geo.accuracy_m)} m` : `±${Math.round(accuracy_m)} m`;

          if (!geo.verified) {
            const isOutside = geo.status === "outside";
            const isInacc = geo.status === "inaccurate";
            const title = isOutside
              ? "You are outside the campus attendance area."
              : (isInacc ? "GPS accuracy is insufficient. Please retry." : (geo.message || "Location verification failed."));
            setStatus(title, geo.message || title, isOutside ? "OUTSIDE CAMPUS" : (isInacc ? "LOW ACCURACY" : geo.status.toUpperCase()), isOutside ? "badge-danger" : "badge-warning", isOutside ? "rgba(244,95,131,0.5)" : "rgba(255,181,71,0.5)");
            idleText.textContent = title;
            camBadge.textContent = isOutside ? "OUTSIDE CAMPUS" : "GPS REJECTED";
            camBadge.className = `badge ${isOutside ? "badge-danger" : "badge-warning"}`;
            resBox.className = "";
            resBox.style.padding = "0";
            resBox.innerHTML = `<div class="auth-status error">${ICONS.xCircle} <span>${escapeHtml(title)}</span></div>`;
            gpsRetryBtn.style.display = "inline-flex";
            verifyBtn.disabled = false;
            return;
          }

          challengeToken = geo.challenge_token || null;
          verifyBtn.style.display = "none";
          setStatus("Location verified. Starting face recognition...", `Within campus radius (${Math.round(geo.distance_m || 0)} m).`, "LOCATION VERIFIED", "badge-success", "rgba(22,189,133,0.5)");
          if (bioReady) {
            await startFaceCamera();
          } else {
            idleText.textContent = "Complete My Face Enrollment first.";
          }
        } catch (err) {
          setStatus("Location verification failed.", err.message || "Could not verify location with server.", "ERROR", "badge-danger", "rgba(244,95,131,0.45)");
          gpsRetryBtn.style.display = "inline-flex";
        } finally {
          verifyBtn.disabled = false;
        }
      },
      (err) => {
        const denied = err.code === 1;
        const timedOut = err.code === 3;
        const msg = denied
          ? "GPS permission denied. Enable location access in your browser settings and retry."
          : (timedOut ? "Location request timed out. Move outdoors or near a window and click Retry." : "GPS unavailable. Ensure device location services are turned on.");
        setStatus(denied ? "GPS permission denied." : (timedOut ? "Location request timed out." : "GPS unavailable."), msg, denied ? "DENIED" : (timedOut ? "TIMEOUT" : "UNAVAILABLE"), "badge-danger", "rgba(244,95,131,0.45)");
        idleText.textContent = msg;
        camBadge.textContent = denied ? "GPS DENIED" : "GPS UNAVAILABLE";
        camBadge.className = "badge badge-danger";
        resBox.className = "";
        resBox.style.padding = "0";
        resBox.innerHTML = `<div class="auth-status error">${ICONS.xCircle} <span>${escapeHtml(msg)}</span></div>`;
        gpsRetryBtn.style.display = "inline-flex";
        verifyBtn.disabled = false;
      },
      { enableHighAccuracy: true, timeout: gpsTimeoutMs, maximumAge: 0 }
    );
  }

  verifyBtn.onclick = () => verifyLocationAndProceed();
  gpsRetryBtn.onclick = () => verifyLocationAndProceed();
  retryBtn.onclick = () => verifyLocationAndProceed();
  stopBtn.onclick = () => {
    cam.stop();
    idle.style.display = "flex";
    camBadge.textContent = "STOPPED";
    camBadge.className = "badge badge-warning";
    stopBtn.style.display = "none";
    retryBtn.style.display = "inline-flex";
  };
}

export async function renderStudentHistory(container) {
  const data = await api("/api/student-portal/me");
  const allRows = data.attendance || [];
  const summary = data.summary;

  const today = new Date();
  let selectedMonth = allRows[0]?.attendance_date?.slice(0, 7) || today.toISOString().slice(0, 7);
  let statusFilter = "all";
  let dateFrom = "";
  let dateTo = "";

  const byDate = new Map();
  allRows.forEach((r) => byDate.set(r.attendance_date, r));

  function buildCalendarHTML(ym) {
    const [yr, mo] = ym.split("-").map(Number);
    if (!yr || !mo) return "";
    const first = new Date(yr, mo - 1, 1);
    const daysInMonth = new Date(yr, mo, 0).getDate();
    const startWeekday = first.getDay();
    const monthLabel = first.toLocaleString([], { month: "long", year: "numeric" });
    const weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

    const cells = [];
    for (let i = 0; i < startWeekday; i++) {
      cells.push(`<div style="height:46px;"></div>`);
    }
    for (let d = 1; d <= daysInMonth; d++) {
      const iso = `${yr}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
      const rec = byDate.get(iso);
      const isToday = iso === today.toISOString().slice(0, 10);
      let bg = "#F5F9FF";
      let border = "#E2ECFA";
      let color = "var(--text-secondary)";
      let tag = "";
      let tip = `${iso} · No session recorded`;
      if (rec) {
        if (rec.status === "Present") {
          bg = "rgba(22,189,133,0.14)";
          border = "rgba(22,189,133,0.45)";
          color = "#0F996B";
          tag = "P";
          tip = `${iso} · Present (${rec.timestamp ? formatTime(rec.timestamp) : ""} · ${rec.method})`;
        } else if (rec.status === "Late") {
          bg = "rgba(255,181,71,0.18)";
          border = "rgba(255,181,71,0.52)";
          color = "#C2780A";
          tag = "L";
          tip = `${iso} · Late (${rec.timestamp ? formatTime(rec.timestamp) : ""} · ${rec.method})`;
        } else {
          bg = "rgba(244,95,131,0.14)";
          border = "rgba(244,95,131,0.45)";
          color = "#D0335B";
          tag = "A";
          tip = `${iso} · Absent`;
        }
      }
      cells.push(`
        <div title="${escapeHtml(tip)}" style="height:46px;border-radius:11px;background:${bg};border:${isToday ? "2px solid var(--blue)" : `1px solid ${border}`};display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;">
          <span class="mono" style="font-size:12px;font-weight:700;color:${color};line-height:1;">${d}</span>
          ${tag ? `<span style="font-size:9px;font-weight:800;color:${color};letter-spacing:0.04em;">${tag}</span>` : ""}
        </div>
      `);
    }

    return `
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
        <div style="font-weight:800;font-size:14px;color:var(--text);">${escapeHtml(monthLabel)}</div>
        <div style="display:flex;gap:12px;font-size:11.5px;color:var(--text-secondary);flex-wrap:wrap;">
          <span><strong style="color:#0F996B;">●</strong> Present</span>
          <span><strong style="color:#C2780A;">●</strong> Late</span>
          <span><strong style="color:#D0335B;">●</strong> Absent</span>
          <span><strong style="color:#C2D4EE;">●</strong> No Session</span>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:6px;margin-bottom:6px;">
        ${weekdays.map((w) => `<div style="text-align:center;font-size:10.5px;font-weight:700;color:var(--text-muted);text-transform:uppercase;">${w}</div>`).join("")}
      </div>
      <div style="display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:6px;">
        ${cells.join("")}
      </div>
    `;
  }

  function render() {
    const filtered = allRows.filter((r) => {
      if (statusFilter !== "all" && r.status !== statusFilter) return false;
      if (dateFrom && r.attendance_date < dateFrom) return false;
      if (dateTo && r.attendance_date > dateTo) return false;
      if (!dateFrom && !dateTo && selectedMonth && !r.attendance_date.startsWith(selectedMonth)) return false;
      return true;
    });

    container.innerHTML = `
      <div class="grid grid-4" style="margin-bottom:18px;">
        <div class="card kpi-card" style="--kpi-accent:#2675F5;"><div class="kpi-value">${summary.total_days}</div><div class="kpi-label">Total Session Days</div></div>
        <div class="card kpi-card" style="--kpi-accent:#16BD85;"><div class="kpi-value text-success">${summary.present_days}</div><div class="kpi-label">Present</div></div>
        <div class="card kpi-card" style="--kpi-accent:#FFB547;"><div class="kpi-value text-warning">${summary.late_days}</div><div class="kpi-label">Late</div></div>
        <div class="card kpi-card" style="--kpi-accent:#F45F83;"><div class="kpi-value text-danger">${summary.absent_days}</div><div class="kpi-label">Absent (${summary.attendance_rate}% rate)</div></div>
      </div>

      <div class="card" style="margin-bottom:18px;">
        <div class="toolbar" style="margin-bottom:12px;">
          <div>
            <div class="card-title">${ICONS.history} My Reports — Day-wise Attendance Calendar</div>
            <div class="card-subtitle">${escapeHtml(data.student.full_name)} · ${escapeHtml(data.student.roll_number)}</div>
          </div>
          <div class="toolbar-group">
            <input id="sh-month" class="input mono" type="month" value="${escapeHtml(selectedMonth)}" style="width:170px;" />
            <button class="btn btn-primary btn-sm" id="sh-csv">${ICONS.download} Export My CSV</button>
          </div>
        </div>
        ${buildCalendarHTML(selectedMonth || allRows[0]?.attendance_date?.slice(0, 7) || today.toISOString().slice(0, 7))}
      </div>

      <div class="card">
        <div class="toolbar">
          <div class="toolbar-group">
            <select id="sh-status" class="select" style="width:140px;">
              <option value="all" ${statusFilter === "all" ? "selected" : ""}>All Status</option>
              <option value="Present" ${statusFilter === "Present" ? "selected" : ""}>Present</option>
              <option value="Late" ${statusFilter === "Late" ? "selected" : ""}>Late</option>
              <option value="Absent" ${statusFilter === "Absent" ? "selected" : ""}>Absent</option>
            </select>
            <input id="sh-from" class="input" type="date" value="${escapeHtml(dateFrom)}" style="width:155px;" />
            <input id="sh-to" class="input" type="date" value="${escapeHtml(dateTo)}" style="width:155px;" />
            <button class="btn btn-sm" id="sh-clear">Clear Filters</button>
          </div>
          <span class="badge badge-blue">${filtered.length} day(s)</span>
        </div>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Date</th><th>Day</th><th>Time</th><th>Status</th><th>Method</th><th>Confidence</th><th>L2 Dist</th></tr></thead>
            <tbody>
              ${filtered.map((a) => {
                const dObj = new Date(a.attendance_date + "T00:00:00");
                const dayName = Number.isNaN(dObj.getTime()) ? "—" : dObj.toLocaleDateString([], { weekday: "short" });
                const badgeCls = a.status === "Present" ? "badge-success" : a.status === "Late" ? "badge-warning" : "badge-danger";
                return `
                  <tr>
                    <td class="mono">${escapeHtml(a.attendance_date)}</td>
                    <td class="text-muted" style="font-size:12px;">${dayName}</td>
                    <td class="mono text-muted" style="font-size:12px;">${a.timestamp ? formatTime(a.timestamp) : "—"}</td>
                    <td><span class="badge ${badgeCls}">${escapeHtml(a.status)}</span></td>
                    <td style="font-size:12px;">${escapeHtml(a.method || "—")}</td>
                    <td class="mono text-cyan">${a.confidence != null ? `${a.confidence}%` : "—"}</td>
                    <td class="mono text-muted">${a.l2_distance != null ? a.l2_distance : "—"}</td>
                  </tr>
                `;
              }).join("") || `<tr><td colspan="7" class="text-muted">No attendance records match the selected filters.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelector("#sh-month").onchange = (e) => { selectedMonth = e.target.value; dateFrom = ""; dateTo = ""; render(); };
    container.querySelector("#sh-status").onchange = (e) => { statusFilter = e.target.value; render(); };
    container.querySelector("#sh-from").onchange = (e) => { dateFrom = e.target.value; render(); };
    container.querySelector("#sh-to").onchange = (e) => { dateTo = e.target.value; render(); };
    container.querySelector("#sh-clear").onclick = () => { statusFilter = "all"; dateFrom = ""; dateTo = ""; selectedMonth = ""; render(); };
    container.querySelector("#sh-csv").onclick = () => downloadCSV("/api/student-portal/attendance.csv", "my_attendance.csv");
  }

  render();
}

export async function renderStudentAccount(container, navigate) {
  const [meRes, portal] = await Promise.all([api("/api/auth/me"), api("/api/student-portal/me")]);
  const user = meRes.user;
  const st = portal.student;
  const bio = portal.biometric;

  container.innerHTML = `
    <div class="grid grid-2" style="margin-bottom:18px;">
      <div class="card">
        <div class="card-header"><div class="card-title">My Profile</div>${enrollmentBadge(bio.enrollment_status)}</div>
        <div style="display:flex;flex-direction:column;gap:12px;">
          <div class="field"><label>Roll Number / Login ID</label><input class="input mono" value="${escapeHtml(user.username.toUpperCase())}" disabled /></div>
          <div class="field"><label>Department / Year / Section</label><input class="input" value="${escapeHtml(`${st.department} · ${st.academic_year} · Sec ${st.section}`)}" disabled /></div>
          <div class="field"><label>Full Name</label><input id="sa-name" class="input" value="${escapeHtml(user.full_name)}" /></div>
          <div class="field"><label>Email</label><input id="sa-email" class="input" type="email" value="${escapeHtml(user.email || "")}" /></div>
          <button class="btn btn-primary" id="sa-save-prof">Save Profile</button>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><div class="card-title">Change Password</div></div>
        <div style="display:flex;flex-direction:column;gap:12px;">
          <div class="field"><label>Current Password</label><input id="sa-cur" class="input" type="password" /></div>
          <div class="field"><label>New Password (min 6)</label><input id="sa-new" class="input" type="password" /></div>
          <div class="field"><label>Confirm New Password</label><input id="sa-cfm" class="input" type="password" /></div>
          <button class="btn btn-primary" id="sa-save-pw">Update Password</button>
        </div>
      </div>
    </div>

    <div class="card" style="border-color:rgba(244,95,131,0.32);">
      <div class="card-header">
        <div>
          <div class="card-title text-danger">${ICONS.shield} Biometric Consent &amp; Data Deletion</div>
          <div class="card-subtitle">Manage your own stored SFace face templates.</div>
        </div>
        ${enrollmentBadge(bio.enrollment_status)}
      </div>
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
        <div class="text-muted" style="font-size:12.5px;">
          ${bio.has_sface_template
            ? `You currently have <strong>${bio.sface_template_count}</strong> SFace template(s) stored. Deleting them revokes consent and removes your face data immediately.`
            : "No biometric face templates are currently stored under your account."}
        </div>
        <div class="toolbar-group">
          <button class="btn btn-sm btn-primary" id="sa-go-face">My Face Enrollment</button>
          <button class="btn btn-sm btn-danger" id="sa-del-bio" ${!bio.has_sface_template ? "disabled" : ""}>Delete My Face Data</button>
        </div>
      </div>
    </div>
  `;

  container.querySelector("#sa-go-face").onclick = () => navigate("student_face");

  container.querySelector("#sa-save-prof").onclick = async () => {
    try {
      const res = await api("/api/account/profile", {
        method: "PUT",
        body: { full_name: container.querySelector("#sa-name").value.trim(), email: container.querySelector("#sa-email").value.trim() },
      });
      localStorage.setItem("fm_user", JSON.stringify(res.user));
      const topName = document.querySelector(".admin-meta strong");
      if (topName) topName.textContent = res.user.full_name;
      showToast("Profile updated.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  container.querySelector("#sa-save-pw").onclick = async () => {
    const cur = container.querySelector("#sa-cur").value;
    const nw = container.querySelector("#sa-new").value;
    const cfm = container.querySelector("#sa-cfm").value;
    if (nw !== cfm) { showToast("New passwords do not match.", "warning"); return; }
    try {
      await api("/api/account/change-password", { method: "POST", body: { current_password: cur, new_password: nw } });
      showToast("Password changed successfully.", "success");
      container.querySelector("#sa-cur").value = "";
      container.querySelector("#sa-new").value = "";
      container.querySelector("#sa-cfm").value = "";
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  container.querySelector("#sa-del-bio").onclick = async () => {
    if (!confirm("Permanently delete your stored biometric face templates and revoke consent?")) return;
    try {
      await api("/api/student-portal/my-biometrics", { method: "DELETE" });
      showToast("Your biometric templates have been deleted.", "success");
      renderStudentAccount(container, navigate);
    } catch (err) {
      showToast(err.message, "error");
    }
  };
}
