// Futuristic Split-Screen Authentication Page — Admin / Staff & Student Login
import { api, closeModal, escapeHtml, openModal, setSession, showToast } from "../api.js";
import { ICONS, logoMarkSVG } from "../icons.js";

export function renderLoginPage(root, onLoginSuccess) {
  let loginRole = "staff"; // staff | student
  let studentMode = "signin"; // signin | activate
  let hideDefaultCreds = false;
  fetch("/api/health").then((r) => r.json()).then((h) => {
    if (h && h.environment === "production") {
      hideDefaultCreds = true;
      const box = root.querySelector(".demo-creds-box");
      if (box) box.style.display = "none";
    }
  }).catch(() => {});

  function renderCard() {
    root.innerHTML = `
      <div class="login-page">
        <section class="login-hero">
          <div class="login-hero-brand">
            ${logoMarkSVG(42)}
            <div>
              <div style="font-size:18px;font-weight:800;letter-spacing:0.12em;" class="grad-text">FACE MATRIX</div>
              <div style="font-size:10px;letter-spacing:0.18em;color:var(--text-muted);font-weight:600;">INTELLIGENCE BEHIND EVERY IDENTITY.</div>
            </div>
          </div>

          <div class="login-visual">
            <div class="mesh-stage">
              <div class="scan-corner tl"></div>
              <div class="scan-corner tr"></div>
              <div class="scan-corner bl"></div>
              <div class="scan-corner br"></div>
              <div class="scan-line"></div>
              <div class="mesh-ring"></div>
              <svg viewBox="0 0 220 260" width="210" height="248" style="z-index:2;filter:drop-shadow(0 0 18px rgba(0,229,255,0.4));">
                <defs>
                  <linearGradient id="meshGrad" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stop-color="#2675F5"/>
                    <stop offset="55%" stop-color="#12CBEA"/>
                    <stop offset="100%" stop-color="#8055F5"/>
                  </linearGradient>
                </defs>
                <path d="M110 18 C162 18 190 66 188 124 C186 180 154 236 110 242 C66 236 34 180 32 124 C30 66 58 18 110 18 Z"
                      fill="rgba(18,203,234,0.08)" stroke="url(#meshGrad)" stroke-width="2.2"/>
                <g stroke="rgba(38,117,245,0.34)" stroke-width="1.1" fill="none">
                  <path d="M52 92 L82 84 L110 92 L138 84 L168 92"/>
                  <path d="M40 124 L74 114 L110 126 L146 114 L180 124"/>
                  <path d="M52 162 L84 152 L110 162 L136 152 L168 162"/>
                  <path d="M70 198 L110 190 L150 198"/>
                  <path d="M82 84 L74 114 L84 152 L110 190 L136 152 L146 114 L138 84"/>
                  <path d="M110 18 L110 242"/>
                  <path d="M52 92 L74 114 L52 162 L70 198 L110 242"/>
                  <path d="M168 92 L146 114 L168 162 L150 198 L110 242"/>
                </g>
                <g fill="#2675F5">
                  <circle cx="82" cy="84" r="2.8"/><circle cx="138" cy="84" r="2.8"/>
                  <circle cx="74" cy="114" r="3.4"/><circle cx="146" cy="114" r="3.4"/>
                  <circle cx="110" cy="126" r="2.8"/><circle cx="110" cy="162" r="3.2"/>
                  <circle cx="84" cy="152" r="2.6"/><circle cx="136" cy="152" r="2.6"/>
                  <circle cx="82" cy="190" r="2.4"/><circle cx="138" cy="190" r="2.4"/>
                </g>
              </svg>
              <div style="position:absolute;bottom:14px;left:14px;right:14px;display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:10px;font-weight:700;color:var(--blue);z-index:5;">
                <span>YUNET + SFACE</span>
                <span>128-D EMBEDDING</span>
                <span>LOCAL ENGINE</span>
              </div>
            </div>
          </div>

          <div class="login-hero-foot">
            <h2>AI-Powered Student Biometric Attendance System</h2>
            <p>
              A next-generation campus identity platform powered by OpenCV YuNet &amp; SFace
              face recognition, automated attendance tracking, and a student self-service portal.
            </p>
            <div class="login-pills">
              <span class="badge badge-cyan">Biometric Attendance</span>
              <span class="badge badge-blue">On-Device Privacy Engine</span>
              <span class="badge badge-violet">Student Portal</span>
            </div>
          </div>
        </section>

        <section class="login-panel-wrap">
          <div class="login-card">
            <div style="display:flex;gap:8px;margin-bottom:18px;">
              <button type="button" class="tab-btn ${loginRole === "staff" ? "active" : ""}" id="tab-role-staff" style="flex:1;">Admin / Staff</button>
              <button type="button" class="tab-btn ${loginRole === "student" ? "active" : ""}" id="tab-role-student" style="flex:1;">Student</button>
            </div>

            ${loginRole === "staff" ? `
              <div style="margin-bottom:20px;">
                <span class="badge badge-cyan" style="margin-bottom:8px;">AI SECURITY CONTROL CENTER</span>
                <h1 style="margin:0 0 6px;font-size:23px;letter-spacing:-0.02em;">Administrator Sign In</h1>
                <p style="margin:0;color:var(--text-secondary);font-size:13px;">Authenticate to access biometric attendance and management tools.</p>
              </div>

              <form id="login-form" style="display:flex;flex-direction:column;gap:14px;">
                <div class="field">
                  <label for="login-username">Username</label>
                  <input id="login-username" class="input" type="text" placeholder="admin" autocomplete="username" required />
                </div>
                <div class="field">
                  <label for="login-password">Password</label>
                  <div class="pw-wrap">
                    <input id="login-password" class="input" type="password" placeholder="Enter your password" autocomplete="current-password" style="padding-right:42px;" required />
                    <button type="button" class="pw-toggle" id="pw-toggle-btn" title="Show or hide password">${ICONS.eye}</button>
                  </div>
                </div>
                <div class="login-row">
                  <label class="checkbox"><input type="checkbox" id="remember-me" checked /><span>Remember me (14 days)</span></label>
                  <a href="#" id="forgot-pw-link" style="font-weight:600;">Forgot password?</a>
                </div>
                <button type="submit" class="btn btn-primary btn-lg" id="login-submit-btn" style="width:100%;margin-top:4px;">
                  Authenticate &amp; Enter Control Center
                </button>
              </form>

              <div id="auth-status-box" class="auth-status">
                <span class="dot" style="color:var(--cyan);"></span>
                <span>Security gateway ready · PBKDF2-HMAC-SHA256 active</span>
              </div>

              ${!hideDefaultCreds ? `
              <div class="demo-creds-box">
                <div style="font-weight:700;color:var(--cyan);margin-bottom:4px;">DEFAULT STAFF ACCOUNTS</div>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                  <span>Admin: <code class="mono">admin</code> / <code class="mono">FaceMatrix@2026</code></span>
                  <button type="button" class="btn btn-sm" id="fill-demo-btn" style="padding:3px 9px;font-size:11px;">Fill Admin</button>
                </div>
                <div style="margin-top:3px;">Staff: <code class="mono">staff</code> / <code class="mono">Staff@2026</code></div>
              </div>
              ` : ""}
            ` : `
              <div style="margin-bottom:18px;">
                <span class="badge badge-violet" style="margin-bottom:8px;">STUDENT SELF-SERVICE PORTAL</span>
                <h1 style="margin:0 0 6px;font-size:23px;letter-spacing:-0.02em;">${studentMode === "signin" ? "Student Sign In" : "Activate Student Login"}</h1>
                <p style="margin:0;color:var(--text-secondary);font-size:13px;">
                  ${studentMode === "signin"
                    ? "Sign in with your Roll Number to view attendance and mark live webcam attendance."
                    : "First time here? Verify your enrolled Roll Number and registered email to set your password."}
                </p>
              </div>

              ${studentMode === "signin" ? `
                <form id="login-form" style="display:flex;flex-direction:column;gap:14px;">
                  <div class="field">
                    <label for="login-username">Roll Number</label>
                    <input id="login-username" class="input mono" type="text" placeholder="e.g., 252U1R6084" autocomplete="username" required />
                  </div>
                  <div class="field">
                    <label for="login-password">Password</label>
                    <div class="pw-wrap">
                      <input id="login-password" class="input" type="password" placeholder="Enter your password" autocomplete="current-password" style="padding-right:42px;" required />
                      <button type="button" class="pw-toggle" id="pw-toggle-btn" title="Show or hide password">${ICONS.eye}</button>
                    </div>
                  </div>
                  <div class="login-row">
                    <label class="checkbox"><input type="checkbox" id="remember-me" checked /><span>Remember me (14 days)</span></label>
                    <a href="#" id="st-mode-toggle" style="font-weight:600;">First time? Set password</a>
                  </div>
                  <button type="submit" class="btn btn-primary btn-lg" id="login-submit-btn" style="width:100%;margin-top:4px;">
                    Sign In to Student Portal
                  </button>
                </form>
              ` : `
                <form id="activate-form" style="display:flex;flex-direction:column;gap:13px;">
                  <div class="field">
                    <label for="act-roll">Enrolled Roll Number</label>
                    <input id="act-roll" class="input mono" type="text" placeholder="e.g., 252U1R6084" required />
                  </div>
                  <div class="field">
                    <label for="act-email">Registered Email Address</label>
                    <input id="act-email" class="input" type="email" placeholder="Email used during enrollment" required />
                  </div>
                  <div class="field">
                    <label for="act-pw">Create Password (min 6 chars)</label>
                    <input id="act-pw" class="input" type="password" minlength="6" placeholder="Choose a secure password" required />
                  </div>
                  <div class="login-row">
                    <label class="checkbox"><input type="checkbox" id="act-remember" checked /><span>Remember me (14 days)</span></label>
                    <a href="#" id="st-mode-toggle" style="font-weight:600;">Already set? Sign in</a>
                  </div>
                  <button type="submit" class="btn btn-success btn-lg" id="act-submit-btn" style="width:100%;margin-top:4px;">
                    Activate Account &amp; Sign In
                  </button>
                </form>
              `}

              <div id="auth-status-box" class="auth-status">
                <span class="dot" style="color:var(--violet);"></span>
                <span>Student portal access · linked to your enrolled record</span>
              </div>
            `}
          </div>
        </section>
      </div>
    `;

    root.querySelector("#tab-role-staff").onclick = () => { loginRole = "staff"; renderCard(); };
    root.querySelector("#tab-role-student").onclick = () => { loginRole = "student"; renderCard(); };

    const statusBox = root.querySelector("#auth-status-box");

    const modeToggle = root.querySelector("#st-mode-toggle");
    if (modeToggle) {
      modeToggle.onclick = (e) => {
        e.preventDefault();
        studentMode = studentMode === "signin" ? "activate" : "signin";
        renderCard();
      };
    }

    const pwBtn = root.querySelector("#pw-toggle-btn");
    const pwInput = root.querySelector("#login-password");
    if (pwBtn && pwInput) {
      pwBtn.onclick = () => {
        const isPw = pwInput.type === "password";
        pwInput.type = isPw ? "text" : "password";
        pwBtn.innerHTML = isPw ? ICONS.eyeOff : ICONS.eye;
      };
    }

    const fillBtn = root.querySelector("#fill-demo-btn");
    if (fillBtn) {
      fillBtn.onclick = () => {
        root.querySelector("#login-username").value = "admin";
        pwInput.value = "FaceMatrix@2026";
        showToast("Admin credentials filled.", "info");
      };
    }

    const forgotLink = root.querySelector("#forgot-pw-link");
    if (forgotLink) {
      forgotLink.onclick = (e) => {
        e.preventDefault();
        openModal(`
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
            <h3 style="margin:0;">Account Password Recovery</h3>
            <button class="btn btn-ghost btn-sm" id="fp-close">✕</button>
          </div>
          <p class="text-muted" style="font-size:13px;margin-top:0;">Enter your username to generate a local 6-digit recovery code (offline project mode).</p>
          <div class="field" style="margin-bottom:12px;">
            <label>Username</label>
            <input id="fp-user" class="input" value="admin" />
          </div>
          <button class="btn btn-primary" id="fp-gen-btn" style="width:100%;">Generate Recovery Code</button>
          <div id="fp-step2" style="margin-top:16px;display:none;">
            <div id="fp-code-msg" class="auth-status success" style="margin-bottom:12px;"></div>
            <div class="field" style="margin-bottom:10px;"><label>Recovery Code</label><input id="fp-code" class="input mono" /></div>
            <div class="field" style="margin-bottom:12px;"><label>New Password (min 6 chars)</label><input id="fp-newpw" class="input" type="password" /></div>
            <button class="btn btn-violet" id="fp-reset-btn" style="width:100%;">Reset Password</button>
          </div>
        `, "440px");

        document.getElementById("fp-close").onclick = closeModal;
        document.getElementById("fp-gen-btn").onclick = async () => {
          const username = document.getElementById("fp-user").value.trim();
          try {
            const res = await api("/api/auth/forgot-password", { method: "POST", body: { username } });
            document.getElementById("fp-step2").style.display = "block";
            document.getElementById("fp-code-msg").innerHTML = `${escapeHtml(res.message)} ${res.reset_code ? `<strong class="mono">CODE: ${res.reset_code}</strong>` : ""}`;
          } catch (err) {
            showToast(err.message, "error");
          }
        };
        document.getElementById("fp-reset-btn").onclick = async () => {
          try {
            const res = await api("/api/auth/reset-password", {
              method: "POST",
              body: {
                username: document.getElementById("fp-user").value.trim(),
                reset_code: document.getElementById("fp-code").value.trim(),
                new_password: document.getElementById("fp-newpw").value,
              },
            });
            showToast(res.message, "success");
            closeModal();
          } catch (err) {
            showToast(err.message, "error");
          }
        };
      };
    }

    const loginForm = root.querySelector("#login-form");
    if (loginForm) {
      loginForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const username = root.querySelector("#login-username").value.trim();
        const password = pwInput.value;
        const rememberMe = root.querySelector("#remember-me").checked;
        const submitBtn = root.querySelector("#login-submit-btn");

        submitBtn.disabled = true;
        submitBtn.innerHTML = `<span class="spinner"></span> Verifying Credentials...`;
        statusBox.className = "auth-status";
        statusBox.innerHTML = `<span class="spinner"></span> Checking salted PBKDF2 hash...`;

        try {
          const data = await api("/api/auth/login", {
            method: "POST",
            body: { username, password, remember_me: rememberMe },
          });
          setSession(data.token, data.user, rememberMe);
          statusBox.className = "auth-status success";
          statusBox.innerHTML = `${ICONS.checkCircle} Identity verified. Loading portal...`;
          setTimeout(() => onLoginSuccess(data.user), 250);
        } catch (err) {
          statusBox.className = "auth-status error";
          statusBox.innerHTML = `${ICONS.xCircle} ${escapeHtml(err.message)}`;
          submitBtn.disabled = false;
          submitBtn.textContent = loginRole === "student" ? "Sign In to Student Portal" : "Authenticate & Enter Control Center";
        }
      });
    }

    const actForm = root.querySelector("#activate-form");
    if (actForm) {
      actForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const roll = root.querySelector("#act-roll").value.trim().toUpperCase();
        const email = root.querySelector("#act-email").value.trim();
        const password = root.querySelector("#act-pw").value;
        const rememberMe = root.querySelector("#act-remember").checked;
        const btn = root.querySelector("#act-submit-btn");

        btn.disabled = true;
        btn.innerHTML = `<span class="spinner"></span> Activating Account...`;
        statusBox.className = "auth-status";
        statusBox.innerHTML = `<span class="spinner"></span> Verifying enrolled student record...`;

        try {
          const data = await api("/api/auth/student/activate", {
            method: "POST",
            body: { roll_number: roll, email, password, remember_me: rememberMe },
          });
          setSession(data.token, data.user, rememberMe);
          statusBox.className = "auth-status success";
          statusBox.innerHTML = `${ICONS.checkCircle} Student account activated! Opening your portal...`;
          setTimeout(() => onLoginSuccess(data.user), 250);
        } catch (err) {
          statusBox.className = "auth-status error";
          statusBox.innerHTML = `${ICONS.xCircle} ${escapeHtml(err.message)}`;
          btn.disabled = false;
          btn.textContent = "Activate Account & Sign In";
        }
      });
    }
  }

  renderCard();
}
