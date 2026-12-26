// Real-Time Biometric Recognition Page (OpenCV YuNet + SFace — NO demo or simulation)
import { api, escapeHtml, formatTime, showToast } from "../api.js";
import { BiometricCamera } from "../camera.js";
import { ICONS } from "../icons.js";

const ALLOWED_MIME = ["image/jpeg", "image/png", "image/webp", "image/bmp"];

export async function renderRecognition(container, navigate, registerCleanup) {
  let cam = null;
  let camStatus = "stopped";
  let recentVerified = [];
  let isScanning = false;
  let modelStatus = null;

  registerCleanup(() => { if (cam) cam.stop(); });

  const [msRes, dashRes, setRes] = await Promise.all([
    api("/api/biometrics/model-status"),
    api("/api/dashboard"),
    api("/api/settings"),
  ]);
  modelStatus = msRes;
  recentVerified = dashRes.recent_recognitions;
  const preferredCameraId = setRes.settings?.preferred_camera_id || "";
  const recognitionTimeoutMs = Math.max(5, Number(setRes.settings?.recognition_timeout_sec || 15)) * 1000;

  const autoStartCam = sessionStorage.getItem("fm_autostart_cam") === "1";
  sessionStorage.removeItem("fm_autostart_cam");

  const modelAlert = !modelStatus.ready
    ? `<div class="auth-status error" style="margin-bottom:16px;">${ICONS.xCircle} <span><strong>Recognition Model Unavailable:</strong> ${escapeHtml(modelStatus.error || "OpenCV models failed to load.")}</span></div>`
    : modelStatus.active_sface_students === 0
      ? `<div class="auth-status" style="margin-bottom:16px;border-color:rgba(255,184,77,0.45);background:rgba(255,184,77,0.08);color:var(--warning);">${ICONS.alert} <span>No real SFace face templates are enrolled yet${modelStatus.legacy_students_needing_reenroll ? ` (${modelStatus.legacy_students_needing_reenroll} legacy student(s) must re-enroll with the real webcam)` : ""}. Enroll a student to enable verification.</span></div>`
      : "";

  container.innerHTML = `
    ${modelAlert}
    <div class="grid grid-recognition" style="margin-bottom:18px;">
      <div class="card card-glow">
        <div class="card-header">
          <div>
            <div class="card-title">${ICONS.scan} Live Biometric Verification Feed</div>
            <div class="card-subtitle">Real webcam · OpenCV YuNet face detection + SFace 128-D embedding matching</div>
          </div>
          <span class="badge badge-warning" id="rec-cam-status">CAMERA STOPPED</span>
        </div>

        <div class="camera-stage" style="max-height:460px;position:relative;">
          <video id="rec-video" playsinline muted style="display:none;width:100%;height:100%;object-fit:cover;"></video>
          <canvas id="rec-overlay" style="display:none;position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4;"></canvas>
          <div id="rec-idle-msg" style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:var(--text-muted);z-index:2;padding:24px;text-align:center;">
            <div style="opacity:0.45;">${ICONS.camera.replace("<svg ", `<svg width="42" height="42" `)}</div>
            <div style="font-size:13.5px;font-weight:600;color:var(--text-secondary);">Webcam Stopped</div>
            <div style="font-size:12px;">Click <strong>Start Camera</strong> to request real webcam access and begin face detection.</div>
          </div>
          <div class="scan-corner tl"></div><div class="scan-corner tr"></div>
          <div class="scan-corner bl"></div><div class="scan-corner br"></div>
          <div class="cam-hud-top" style="z-index:5;">
            <span class="hud-chip">MODEL: ${escapeHtml(modelStatus.model_name || "SFace")} · 128-D</span>
            <span class="hud-chip" id="rec-face-chip">${modelStatus.active_sface_students} ENROLLED</span>
          </div>
          <div class="cam-hud-bottom" style="z-index:5;">
            <span class="hud-chip" id="rec-hud-left">Camera idle — awaiting start</span>
            <span class="hud-chip" id="rec-hud-state">IDLE</span>
          </div>
        </div>

        <div class="toolbar" style="margin-top:14px;margin-bottom:0;">
          <div class="toolbar-group">
            <button class="btn btn-primary" id="rec-start-btn" ${!modelStatus.ready ? "disabled" : ""}>${ICONS.camera} Start Camera</button>
            <button class="btn" id="rec-stop-btn" disabled>Stop Camera</button>
            <button class="btn btn-success" id="rec-scan-btn" disabled>${ICONS.scan} Scan &amp; Verify</button>
            <label class="btn" style="cursor:${modelStatus.ready ? "pointer" : "not-allowed"};" title="Verify using a real uploaded photo (does not auto-mark attendance unless enabled in Settings)">${ICONS.upload} Upload Fallback<input type="file" id="rec-upload" accept="image/jpeg,image/png,image/webp,image/bmp" hidden ${!modelStatus.ready ? "disabled" : ""} /></label>
          </div>
        </div>

        <div style="margin-top:10px;font-size:11.5px;color:var(--text-muted);display:flex;align-items:center;gap:6px;">
          ${ICONS.shield}
          <span>Live webcam performs a 3-frame liveness &amp; anti-spoof burst before marking attendance. Uploaded photos verify identity only and do not automatically mark attendance.</span>
        </div>
      </div>

      <div class="card" id="rec-result-panel">
        <div class="card-header">
          <div>
            <div class="card-title">Verification Result</div>
            <div class="card-subtitle">Live cosine similarity &amp; Euclidean distance against SQLite templates</div>
          </div>
          <span class="badge badge-cyan" id="rec-state-badge">READY</span>
        </div>
        <div id="rec-result-body" class="loading-center" style="padding:46px 14px;">
          <div style="opacity:0.45;">${ICONS.scan.replace("<svg ", `<svg width="46" height="46" `)}</div>
          <div style="text-align:center;font-size:13px;">Awaiting live camera frame.<br/><span class="text-dim">Every result comes from genuine YuNet detection and SFace template comparison.</span></div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <div>
          <div class="card-title">${ICONS.history} Recent Verification Attempts</div>
          <div class="card-subtitle">Real database log of live webcam &amp; uploaded photo checks</div>
        </div>
        <button class="btn btn-sm" id="rec-goto-live">Open Live Attendance →</button>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>Student</th><th>Roll No</th><th>Time</th><th>Source</th><th>Cosine Score</th><th>L2 Dist</th><th>Proc Time</th><th>Status</th></tr>
          </thead>
          <tbody id="rec-recent-tbody"></tbody>
        </table>
      </div>
    </div>
  `;

  const video = container.querySelector("#rec-video");
  const overlay = container.querySelector("#rec-overlay");
  const idleMsg = container.querySelector("#rec-idle-msg");
  cam = new BiometricCamera(video, overlay);

  const statusBadge = container.querySelector("#rec-cam-status");
  const stateBadge = container.querySelector("#rec-state-badge");
  const startBtn = container.querySelector("#rec-start-btn");
  const stopBtn = container.querySelector("#rec-stop-btn");
  const scanBtn = container.querySelector("#rec-scan-btn");
  const hudLeft = container.querySelector("#rec-hud-left");
  const hudState = container.querySelector("#rec-hud-state");
  const faceChip = container.querySelector("#rec-face-chip");

  function setPipelineState(label, badgeClass, detailText) {
    hudState.textContent = label.toUpperCase();
    stateBadge.textContent = label.toUpperCase();
    stateBadge.className = `badge ${badgeClass}`;
    if (detailText) hudLeft.textContent = detailText;
  }

  function renderRecent() {
    const tb = container.querySelector("#rec-recent-tbody");
    if (!recentVerified.length) {
      tb.innerHTML = `<tr><td colspan="8" class="text-muted">No verification attempts recorded yet.</td></tr>`;
      return;
    }
    tb.innerHTML = recentVerified.slice(0, 8).map((r) => `
      <tr>
        <td><strong>${escapeHtml(r.full_name || "UNKNOWN FACE")}</strong></td>
        <td class="mono text-muted">${escapeHtml(r.roll_number || "—")}</td>
        <td class="mono text-muted" style="font-size:12px;">${formatTime(r.timestamp)}</td>
        <td class="text-muted" style="font-size:11.5px;">${escapeHtml(r.source || "webcam")}</td>
        <td class="mono ${r.matched ? "text-cyan" : "text-warning"}">${r.confidence != null ? `${r.confidence}%` : "—"}</td>
        <td class="mono text-muted">${r.l2_distance != null ? r.l2_distance : "—"}</td>
        <td class="mono text-muted">${r.calc_time_ms != null ? `${r.calc_time_ms} ms` : "—"}</td>
        <td>${r.matched ? `<span class="badge badge-success">Verified</span>` : `<span class="badge badge-danger">Unknown / Rejected</span>`}</td>
      </tr>
    `).join("");
  }

  function renderFailure(code, message, extra = null) {
    const body = container.querySelector("#rec-result-body");
    body.className = "";
    body.style.padding = "0";
    const isMulti = code === "multiple_faces";
    const title = isMulti
      ? "Multiple Faces Detected"
      : code === "no_face"
        ? "No Face Detected"
        : code === "poor_quality"
          ? "Image Quality Check Failed"
          : code === "no_templates"
            ? "No Enrolled Templates"
            : code === "model_unavailable"
              ? "Recognition Model Unavailable"
              : "Recognition Failed";
    setPipelineState(title, isMulti ? "badge-warning" : "badge-danger", message);

    body.innerHTML = `
      <div class="auth-status ${isMulti ? "" : "error"}" style="margin:0 0 12px;flex-direction:column;align-items:flex-start;gap:6px;${isMulti ? "border-color:rgba(255,184,77,0.5);background:rgba(255,184,77,0.1);color:var(--warning);" : ""}">
        <div style="display:flex;align-items:center;gap:8px;font-weight:700;font-size:14.5px;">
          ${isMulti ? ICONS.alert : ICONS.xCircle} ${escapeHtml(title)}
        </div>
        <div style="font-size:12.5px;line-height:1.45;">${escapeHtml(message)}</div>
      </div>
      ${extra?.quality ? `
        <div style="padding:12px;border-radius:10px;border:1px solid var(--border);background:var(--bg-soft);font-family:var(--font-mono);font-size:11.5px;display:grid;grid-template-columns:repeat(3,1fr);gap:8px;">
          <div><small class="text-muted">Face px</small><div>${extra.quality.face_width_px}×${extra.quality.face_height_px}</div></div>
          <div><small class="text-muted">Brightness</small><div>${extra.quality.brightness}</div></div>
          <div><small class="text-muted">Sharpness</small><div>${extra.quality.sharpness}</div></div>
        </div>
      ` : ""}
    `;
  }

  function renderResult(res) {
    const body = container.querySelector("#rec-result-body");
    body.className = "";
    body.style.padding = "0";
    const matched = Boolean(res.matched && res.student);
    const livenessFailed = res.status === "liveness_failed";
    const wifiBlocked = res.status === "wifi_unavailable" || res.status === "wifi_unauthorized";
    const st = res.student || res.best_match_candidate;

    if (matched) {
      setPipelineState("Student Verified", "badge-success", `VERIFIED: ${res.student.roll_number} — ${res.student.full_name}`);
    } else if (wifiBlocked) {
      setPipelineState(res.status === "wifi_unavailable" ? "Wi-Fi Unavailable" : "Wi-Fi Unauthorized", "badge-warning", res.reason || "College Wi-Fi check failed.");
    } else if (livenessFailed) {
      setPipelineState("Liveness Failed", "badge-danger", res.reason || "Liveness check failed.");
    } else if (res.status === "ambiguous") {
      setPipelineState("Ambiguous Match", "badge-warning", res.reason || "Rescan clearly.");
    } else {
      setPipelineState("Unknown Face", "badge-danger", "No enrolled template met verification threshold.");
    }

    const headerColor = matched ? "rgba(22,189,133,0.45)" : "rgba(244,95,131,0.45)";
    const headerBg = matched ? "rgba(22,189,133,0.08)" : "rgba(244,95,131,0.08)";
    const accentVar = matched ? "var(--success)" : "var(--danger)";

    body.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;padding:14px;border-radius:12px;margin-bottom:12px;border:1px solid ${headerColor};background:${headerBg};">
        <div style="display:flex;align-items:center;gap:12px;">
          ${matched && res.student?.thumbnail_b64
            ? `<img src="${res.student.thumbnail_b64}" style="width:54px;height:54px;border-radius:12px;object-fit:cover;border:2px solid var(--success);" />`
            : `<div class="avatar" style="width:48px;height:48px;font-size:16px;border-color:${accentVar};">${matched ? "OK" : "?"}</div>`}
          <div>
            <div style="font-weight:700;font-size:16px;color:${accentVar};">${matched ? escapeHtml(st.full_name) : (livenessFailed ? "LIVENESS CHECK FAILED" : "UNKNOWN FACE")}</div>
            <div class="mono" style="font-size:12px;color:${accentVar};">
              ${matched ? escapeHtml(st.roll_number) : escapeHtml(res.reason || "Not matched to any enrolled student")}
            </div>
            <div style="font-size:11px;color:var(--text-muted);margin-top:2px;">
              Source: ${escapeHtml(res.source === "image-upload" ? "Uploaded Photo (non-live)" : `Live Webcam (${res.frames_analyzed} frames)`)}
            </div>
          </div>
        </div>
        <div style="text-align:right;">
          <div class="mono" style="font-size:24px;font-weight:800;color:${accentVar};">${res.similarity != null ? res.similarity.toFixed(3) : "—"}</div>
          <div style="font-size:10px;color:var(--text-muted);">COSINE (≥${res.threshold_used})</div>
        </div>
      </div>

      ${res.attendance ? `
        <div class="auth-status ${(res.attendance.recorded || res.attendance.already_marked) ? "success" : ""}" style="margin:0 0 12px;${(!res.attendance.recorded && !res.attendance.already_marked) ? "border-color:rgba(255,184,77,0.45);background:rgba(255,184,77,0.08);color:var(--warning);" : ""}">
          ${(res.attendance.recorded || res.attendance.already_marked) ? ICONS.checkCircle : ICONS.alert}
          <span>${escapeHtml(res.attendance.message)}</span>
        </div>
      ` : ""}

      <div style="padding:11px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg-soft);font-family:var(--font-mono);font-size:11px;line-height:1.65;margin-bottom:12px;">
        <div>Model: <strong class="text-cyan">${escapeHtml(res.model_name)}</strong> · Templates compared: <strong>${res.templates_compared}</strong> (${res.students_compared} students)</div>
        <div>L2 Distance: <strong class="${res.l2_distance <= res.l2_threshold_used ? "text-success" : "text-warning"}">${res.l2_distance}</strong> (≤ ${res.l2_threshold_used}) · Angle: <strong>${res.angle_deg}°</strong> · Time: <strong>${res.processing_ms} ms</strong></div>
        ${res.liveness ? `<div>Liveness: <strong class="${res.liveness.passed ? "text-success" : "text-warning"}">${res.liveness.passed ? "PASSED" : "NOT PASSED"}</strong> — ${escapeHtml(res.liveness.reason)}</div>` : ""}
        ${res.quality ? `<div>Quality: <strong>${res.quality.quality_score}</strong> · Face: <strong>${res.quality.face_width_px}×${res.quality.face_height_px} px</strong> · Sharpness: <strong>${res.quality.sharpness}</strong></div>` : ""}
      </div>

      ${(res.candidates && res.candidates.length) ? `
        <div>
          <div style="font-size:11px;color:var(--text-muted);text-transform:uppercase;letter-spacing:0.06em;margin-bottom:8px;">Closest Enrolled Candidates (Real SFace Scores)</div>
          ${res.candidates.map((c) => `
            <div style="margin-bottom:7px;">
              <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px;">
                <span><strong>${escapeHtml(c.full_name)}</strong> <span class="mono text-muted">(${escapeHtml(c.roll_number)})</span></span>
                <span class="mono ${c.passed_threshold ? "text-success" : "text-muted"}">cos=${c.similarity.toFixed(3)} · L2=${c.l2_distance.toFixed(3)}</span>
              </div>
              <div class="progress-track" style="height:6px;"><div class="progress-fill" style="width:${Math.max(2, c.confidence_pct)}%;background:${c.passed_threshold ? "var(--success)" : "var(--danger)"};"></div></div>
            </div>
          `).join("")}
        </div>
      ` : ""}
    `;

    recentVerified.unshift({
      full_name: matched ? st.full_name : null,
      roll_number: matched ? st.roll_number : null,
      timestamp: res.timestamp,
      matched,
      source: res.source,
      confidence: res.confidence_pct,
      l2_distance: res.l2_distance,
      calc_time_ms: res.processing_ms,
    });
    renderRecent();
  }

  async function callRecognize(body) {
    if (isScanning) return;
    isScanning = true;
    scanBtn.disabled = true;
    try {
      setPipelineState("Extracting biometric features", "badge-cyan", "Running YuNet alignment + SFace 128-D extraction...");
      const token = sessionStorage.getItem("fm_token") || localStorage.getItem("fm_token");
      const ctrl = new AbortController();
      const timeoutId = setTimeout(() => ctrl.abort(), recognitionTimeoutMs);
      let resp;
      try {
        resp = await fetch("/api/recognize", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          body: JSON.stringify(body),
          signal: ctrl.signal,
        });
      } finally {
        clearTimeout(timeoutId);
      }
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        renderFailure(data.code || "recognition_error", data.detail || "Recognition failed.", data);
        showToast(data.detail || "Recognition failed.", "error");
        return;
      }
      setPipelineState("Comparing enrolled templates", "badge-blue", "Comparing embedding against SQLite gallery...");
      renderResult(data);
      if (data.matched) {
        showToast(`Verified: ${data.student.full_name}`, "success");
      } else {
        showToast(data.status === "liveness_failed" ? "Liveness check failed." : "UNKNOWN FACE — not verified.", "warning");
      }
    } catch (err) {
      const msg = err.name === "AbortError"
        ? `Recognition timed out after ${recognitionTimeoutMs / 1000}s.`
        : (err.message || "Unable to reach recognition server.");
      renderFailure("network_error", msg);
      showToast(msg, "error");
    } finally {
      isScanning = false;
      if (cam.mode === "webcam") scanBtn.disabled = false;
    }
  }

  startBtn.onclick = async () => {
    setPipelineState("Camera initializing", "badge-cyan", "Requesting browser webcam permission...");
    statusBadge.textContent = "INITIALIZING";
    statusBadge.className = "badge badge-cyan";
    try {
      camStatus = await cam.startWebcam(preferredCameraId);
      idleMsg.style.display = "none";
      statusBadge.textContent = "LIVE WEBCAM";
      statusBadge.className = "badge badge-success";
      stopBtn.disabled = false;
      scanBtn.disabled = false;
      setPipelineState("Camera ready", "badge-success", "Detecting face in live webcam stream...");

      // Real-time YuNet bounding box detection loop
      cam.startDetectionLoop(
        (frame) => api("/api/biometrics/detect", { method: "POST", body: { image_b64: frame } }),
        (det, err) => {
          if (isScanning) return;
          if (err) {
            faceChip.textContent = "DETECTION ERROR";
            setPipelineState("Recognition failed", "badge-danger", err.message);
            return;
          }
          if (det.face_count === 0) {
            faceChip.textContent = "NO FACE";
            setPipelineState("Detecting face", "badge-warning", "Position your face clearly in front of the webcam.");
          } else if (det.face_count === 1) {
            faceChip.textContent = `FACE ${Math.round(det.faces[0].score * 100)}%`;
            setPipelineState("Camera ready", "badge-success", "Face detected — click Scan & Verify.");
          } else {
            faceChip.textContent = `${det.face_count} FACES`;
            setPipelineState("Multiple faces detected", "badge-warning", `${det.face_count} faces in frame — ensure only one person is visible.`);
          }
        },
        800
      );
    } catch (err) {
      camStatus = "stopped";
      idleMsg.style.display = "flex";
      statusBadge.textContent = "CAMERA ERROR";
      statusBadge.className = "badge badge-danger";
      setPipelineState("Recognition failed", "badge-danger", err.message);
      renderFailure("camera_error", err.message);
      showToast(err.message, "error");
    }
  };

  stopBtn.onclick = () => {
    cam.stop();
    camStatus = "stopped";
    idleMsg.style.display = "flex";
    statusBadge.textContent = "CAMERA STOPPED";
    statusBadge.className = "badge badge-warning";
    stopBtn.disabled = true;
    scanBtn.disabled = true;
    faceChip.textContent = `${modelStatus.active_sface_students} ENROLLED`;
    setPipelineState("Idle", "badge-cyan", "Camera stopped");
  };

  scanBtn.onclick = async () => {
    if (cam.mode !== "webcam") {
      showToast("Start the live webcam first to scan and verify.", "warning");
      return;
    }
    setPipelineState("Processing image", "badge-cyan", "Capturing 3-frame live burst for liveness & verification...");
    const frames = await cam.captureBurst(3, 260);
    if (!frames.length) {
      renderFailure("camera_error", "Could not capture a frame from the active webcam stream.");
      return;
    }
    await callRecognize({ frames_b64: frames, source: "webcam" });
  };

  container.querySelector("#rec-upload").onchange = (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (!ALLOWED_MIME.includes(file.type)) {
      renderFailure("invalid_file_type", "Unsupported file type. Please upload a JPEG, PNG, WEBP, or BMP image.");
      showToast("Unsupported file type.", "error");
      return;
    }
    setPipelineState("Processing image", "badge-cyan", `Analyzing uploaded image "${file.name}"...`);
    const reader = new FileReader();
    reader.onload = () => callRecognize({ image_b64: reader.result, source: "image-upload" });
    reader.readAsDataURL(file);
  };

  container.querySelector("#rec-goto-live").onclick = () => navigate("live_attendance");
  renderRecent();
  if (autoStartCam && modelStatus.ready) {
    startBtn.click();
  }
}
