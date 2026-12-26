// FACE MATRIX — Main SPA Shell, Collapsible Sidebar, Topbar & Router
import { api, clearSession, escapeHtml, formatDateTime, getStoredUser, getToken, setUnauthorizedHandler, showToast } from "./api.js";
import { ICONS, logoMarkSVG } from "./icons.js";
import { renderAnalytics } from "./pages/analytics.js";
import { renderDashboard } from "./pages/dashboard.js";
import { renderEnrollment } from "./pages/enrollment.js";
import { renderHistory } from "./pages/history.js?v=3.1";
import { renderLiveAttendance } from "./pages/live_attendance.js";
import { renderLoginPage } from "./pages/login.js";
import { renderPrivacy } from "./pages/privacy.js";
import { renderRecognition } from "./pages/recognition.js";
import { renderSettings } from "./pages/settings.js";
import { renderStudentAccount, renderStudentDashboard, renderStudentFace, renderStudentHistory, renderStudentScan } from "./pages/student_portal.js";
import { renderStudents } from "./pages/students.js";

const STAFF_NAV_ITEMS = [
  { section: "Control Center" },
  { id: "dashboard", label: "Overview Dashboard", icon: "dashboard", crumb: "Dashboard" },
  { id: "enrollment", label: "Add Student Account", icon: "enroll", crumb: "Add Student" },
  { id: "recognition", label: "Biometric Recognition", icon: "scan", crumb: "Recognition" },
  { id: "live_attendance", label: "Live Attendance", icon: "live", crumb: "Live Attendance" },
  { section: "Records & Analytics" },
  { id: "students", label: "Student Management", icon: "students", crumb: "Students" },
  { id: "history", label: "Attendance History", icon: "history", crumb: "History" },
  { id: "analytics", label: "Analytics & Reports", icon: "analytics", crumb: "Analytics" },
  { section: "System" },
  { id: "settings", label: "Settings", icon: "settings", crumb: "Settings" },
  { id: "privacy", label: "Privacy & Security", icon: "shield", crumb: "Privacy & Security" },
];

const STUDENT_NAV_ITEMS = [
  { section: "Student Dashboard" },
  { id: "student_dashboard", label: "My Dashboard", icon: "dashboard", crumb: "My Dashboard" },
  { id: "student_face", label: "My Face Enrollment", icon: "camera", crumb: "My Face Enrollment" },
  { id: "student_scan", label: "Mark Attendance", icon: "scan", crumb: "Mark Attendance" },
  { id: "student_history", label: "My Attendance History", icon: "history", crumb: "Attendance History" },
  { id: "student_reports", label: "My Reports", icon: "analytics", crumb: "My Reports" },
  { id: "student_account", label: "My Profile", icon: "settings", crumb: "My Profile" },
];

function isStudentUser() {
  return String(currentUser?.role || "").toLowerCase() === "student";
}

function activeNavItems() {
  return isStudentUser() ? STUDENT_NAV_ITEMS : STAFF_NAV_ITEMS;
}

const RENDERERS = {
  dashboard: renderDashboard,
  enrollment: renderEnrollment,
  recognition: renderRecognition,
  live_attendance: renderLiveAttendance,
  students: renderStudents,
  history: renderHistory,
  analytics: renderAnalytics,
  settings: renderSettings,
  privacy: renderPrivacy,
  student_dashboard: renderStudentDashboard,
  student_scan: renderStudentScan,
  student_face: renderStudentFace,
  student_history: renderStudentHistory,
  student_reports: renderStudentHistory,
  student_account: renderStudentAccount,
};

let currentUser = null;
let currentPage = "dashboard";
let sidebarCollapsed = false;
let cleanupFns = [];
let clockInterval = null;
let notifOpen = false;
let handlingUnauthorized = false;
let isBootstrapping = true;

const root = document.getElementById("app");

function runCleanups() {
  cleanupFns.forEach((fn) => { try { fn(); } catch {} });
  cleanupFns = [];
}

function registerCleanup(fn) {
  cleanupFns.push(fn);
}

function showLogin() {
  runCleanups();
  if (clockInterval) { clearInterval(clockInterval); clockInterval = null; }
  currentUser = null;
  renderLoginPage(root, (user) => {
    handlingUnauthorized = false;
    currentUser = user;
    const home = isStudentUser() ? "student_dashboard" : "dashboard";
    currentPage = home;
    renderShell();
    navigate(home);
  });
}

setUnauthorizedHandler(() => {
  if (handlingUnauthorized) return;
  handlingUnauthorized = true;
  if (!isBootstrapping) {
    showToast("Session expired. Please log in again.", "warning");
  }
  showLogin();
});

async function handleLogout() {
  try { await api("/api/auth/logout", { method: "POST" }); } catch {}
  clearSession();
  showToast("Logged out securely.", "info");
  showLogin();
}

function renderShell() {
  const initials = (currentUser?.full_name || "AD").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();

  root.innerHTML = `
    <div class="app-shell">
      <aside class="sidebar ${sidebarCollapsed ? "collapsed" : ""}" id="fm-sidebar">
        <div class="sidebar-brand">
          <div style="display:flex;align-items:center;gap:10px;overflow:hidden;">
            ${logoMarkSVG(34)}
            <div class="brand-text" style="white-space:nowrap;">
              <div style="font-weight:800;font-size:14.5px;letter-spacing:0.1em;" class="grad-text">FACE MATRIX</div>
              <div style="font-size:9px;letter-spacing:0.14em;color:var(--text-muted);">AI IDENTITY SUITE</div>
            </div>
          </div>
          <button class="sidebar-collapse-btn" id="sidebar-toggle" title="Toggle sidebar">
            ${sidebarCollapsed ? ICONS.chevronRight : ICONS.chevronLeft}
          </button>
        </div>

        <nav class="sidebar-nav">
          ${activeNavItems().map((item) => item.section
            ? `<div class="nav-section-label">${escapeHtml(item.section)}</div>`
            : `<button class="nav-item ${currentPage === item.id ? "active" : ""}" data-route="${item.id}" title="${escapeHtml(item.label)}">
                 ${ICONS[item.icon]}<span class="nav-label">${escapeHtml(item.label)}</span>
               </button>`
          ).join("")}
          <div style="flex:1;"></div>
          <button class="nav-item logout" id="nav-logout-btn" title="Logout">
            ${ICONS.logout}<span class="nav-label">Logout</span>
          </button>
        </nav>

        <div class="sidebar-footer">
          <div class="sidebar-footer-text">
            <div class="mono text-cyan" style="font-size:10px;">FACE MATRIX</div>
            <div>v2.4 · Local SQLite Engine</div>
          </div>
        </div>
      </aside>

      <div class="main-area">
        <header class="topbar">
          <div class="topbar-left">
            <div class="topbar-title" id="topbar-title">Overview Dashboard</div>
            <div class="breadcrumb">
              <span>FACE MATRIX</span>
              <span>/</span>
              <span class="current" id="topbar-crumb">Dashboard</span>
            </div>
          </div>

          <div class="topbar-right">
            ${!isStudentUser() ? `
            <div class="search-box">
              ${ICONS.search}
              <input id="global-search-input" type="text" placeholder="Search students..." autocomplete="off" />
              <div id="global-search-results" class="search-results-pop" style="display:none;"></div>
            </div>
            ` : ""}

            <div class="clock-pill" id="live-clock">--:--:--</div>

            <div class="cam-pill" title="Browser MediaDevices Webcam API Ready">
              <span class="dot"></span><span>Camera Ready</span>
            </div>

            ${!isStudentUser() ? `
            <button class="icon-btn" id="notif-btn" title="Notifications">
              ${ICONS.bell}<span class="notif-dot"></span>
            </button>
            ` : ""}

            <div class="admin-chip">
              <div class="avatar">${escapeHtml(initials)}</div>
              <div class="admin-meta">
                <strong>${escapeHtml(currentUser?.full_name || "Admin")}</strong>
                <small>${escapeHtml(currentUser?.role || "Administrator")}</small>
              </div>
            </div>
          </div>
        </header>

        <main class="page-content" id="page-content"></main>
      </div>
    </div>
    <div id="notif-container"></div>
  `;

  // Sidebar collapse
  document.getElementById("sidebar-toggle").onclick = () => {
    sidebarCollapsed = !sidebarCollapsed;
    const sb = document.getElementById("fm-sidebar");
    sb.classList.toggle("collapsed", sidebarCollapsed);
    document.getElementById("sidebar-toggle").innerHTML = sidebarCollapsed ? ICONS.chevronRight : ICONS.chevronLeft;
  };

  // Nav routing
  document.querySelectorAll("[data-route]").forEach((btn) => {
    btn.onclick = () => navigate(btn.dataset.route);
  });
  document.getElementById("nav-logout-btn").onclick = handleLogout;

  // Live clock
  const updateClock = () => {
    const el = document.getElementById("live-clock");
    if (!el) return;
    const now = new Date();
    el.textContent = now.toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  };
  updateClock();
  if (clockInterval) clearInterval(clockInterval);
  clockInterval = setInterval(updateClock, 1000);

  // Global search (staff/admin only)
  const sInput = document.getElementById("global-search-input");
  const sPop = document.getElementById("global-search-results");
  if (sInput && sPop) {
    let sTimer;
    sInput.oninput = () => {
      clearTimeout(sTimer);
      const q = sInput.value.trim();
      if (q.length < 2) { sPop.style.display = "none"; return; }
      sTimer = setTimeout(async () => {
        try {
          const res = await api(`/api/search?q=${encodeURIComponent(q)}`);
          if (!res.students.length) {
            sPop.innerHTML = `<div class="search-result-item text-muted">No students found</div>`;
          } else {
            sPop.innerHTML = res.students.map((st) => `
              <div class="search-result-item" data-jump-students>
                <div><strong>${escapeHtml(st.full_name)}</strong><div class="mono text-muted" style="font-size:11px;">${escapeHtml(st.roll_number)}</div></div>
                <span class="badge badge-cyan">View</span>
              </div>
            `).join("");
            sPop.querySelectorAll("[data-jump-students]").forEach((el) => {
              el.onclick = () => { sPop.style.display = "none"; sInput.value = ""; navigate("students"); };
            });
          }
          sPop.style.display = "block";
        } catch {}
      }, 220);
    };
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".search-box")) sPop.style.display = "none";
    });
  }

  // Notifications popover (staff/admin only)
  const notifBtn = document.getElementById("notif-btn");
  if (notifBtn) {
    notifBtn.onclick = async () => {
      const holder = document.getElementById("notif-container");
      if (notifOpen) { holder.innerHTML = ""; notifOpen = false; return; }
      notifOpen = true;
      try {
        const { notifications } = await api("/api/notifications");
        holder.innerHTML = `
          <div class="notif-pop">
            <div class="notif-head"><span>Recent Activity</span><button class="btn btn-ghost btn-sm" id="notif-close" style="padding:2px 6px;">✕</button></div>
            ${notifications.map((n) => `
              <div class="notif-item">
                <div style="font-weight:600;color:${n.type === "success" ? "var(--success)" : "var(--warning)"};">${escapeHtml(n.title)}</div>
                <div class="text-muted" style="font-size:11.5px;">${escapeHtml(n.detail)}</div>
                <div class="mono text-dim" style="font-size:10px;margin-top:2px;">${formatDateTime(n.timestamp)}</div>
              </div>
            `).join("") || `<div class="notif-item text-muted">No notifications yet.</div>`}
          </div>
        `;
        document.getElementById("notif-close").onclick = () => { holder.innerHTML = ""; notifOpen = false; };
      } catch {
        notifOpen = false;
      }
    };
  }
}

async function navigate(pageId) {
  const allowed = activeNavItems().map((i) => i.id).filter(Boolean);
  const fallback = isStudentUser() ? "student_dashboard" : "dashboard";
  const target = (RENDERERS[pageId] && allowed.includes(pageId)) ? pageId : fallback;
  runCleanups();
  currentPage = target;

  document.querySelectorAll("[data-route]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.route === target);
  });

  const meta = activeNavItems().find((i) => i.id === target);
  if (meta) {
    document.getElementById("topbar-title").textContent = meta.label;
    document.getElementById("topbar-crumb").textContent = meta.crumb;
  }

  const content = document.getElementById("page-content");
  if (!content) return;
  try {
    await RENDERERS[target](content, navigate, registerCleanup);
  } catch (err) {
    content.innerHTML = `<div class="card"><div class="auth-status error">${ICONS.xCircle} ${escapeHtml(err.message)}</div></div>`;
  }
}

async function bootstrap() {
  isBootstrapping = true;
  const token = getToken();
  const storedUser = getStoredUser();
  if (!token) {
    isBootstrapping = false;
    showLogin();
    return;
  }
  try {
    const { user } = await api("/api/auth/me");
    handlingUnauthorized = false;
    currentUser = user || storedUser;
    renderShell();
    navigate(isStudentUser() ? "student_dashboard" : "dashboard");
  } catch {
    showLogin();
  } finally {
    isBootstrapping = false;
  }
}

// Keep tabs in sync if another tab switches account (Admin <-> Student) or logs out
window.addEventListener("storage", (e) => {
  if (e.key === "fm_session_token" || e.key === "fm_user") {
    bootstrap();
  }
});

bootstrap();
