/**
 * SERS — Shared API client, auth helpers, sidebar, toasts, formatters.
 */

// ── Dynamic API base ──────────────────────────────────────────────────────────
// file:// or Live Server (5500/5501) or React dev server (3000) → backend at :8000
// Served by FastAPI itself (/app) → same origin
const _port  = window.location.port;
const _proto = window.location.protocol;
const _devPorts = ['5500','5501','5502','3000','4200','8080'];
const API_BASE = (
  _proto === 'file:' || _devPorts.includes(_port)
) ? 'http://localhost:8000' : window.location.origin;

// ── Auth token store ──────────────────────────────────────────────────────────
const Auth = {
  get token()     { return localStorage.getItem('sers_token'); },
  get role()      { return localStorage.getItem('sers_role'); },
  get name()      { return localStorage.getItem('sers_name'); },
  get hospitalId(){ return localStorage.getItem('sers_hospital_id'); },

  save(token, role, name, hospitalId) {
    localStorage.setItem('sers_token', token);
    localStorage.setItem('sers_role',  role);
    localStorage.setItem('sers_name',  name);
    if (hospitalId != null) localStorage.setItem('sers_hospital_id', String(hospitalId));
    else localStorage.removeItem('sers_hospital_id');
  },

  clear() {
    ['sers_token','sers_role','sers_name','sers_hospital_id']
      .forEach(k => localStorage.removeItem(k));
  },

  isLoggedIn() { return !!this.token; },
};

// ── Fetch wrapper ─────────────────────────────────────────────────────────────
async function apiFetch(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (Auth.token) headers['Authorization'] = `Bearer ${Auth.token}`;
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

// ── API methods ───────────────────────────────────────────────────────────────
const API = {
  health: () => apiFetch('/api/v1/health'),
  login:  (body) => apiFetch('/api/v1/auth/login', { method: 'POST', body: JSON.stringify(body) }),
  me:     () => apiFetch('/api/v1/auth/me'),
  report: (body) => apiFetch('/api/v1/incidents/report', { method: 'POST', body: JSON.stringify(body) }),

  // GET /api/v1/alerts/live?status=&severity=&limit=
  alerts(params = {}) {
    const q = new URLSearchParams();
    if (params.status)   q.set('status',   params.status);
    if (params.severity) q.set('severity', params.severity);
    if (params.limit)    q.set('limit',    params.limit);
    const qs = q.toString();
    return apiFetch('/api/v1/alerts/live' + (qs ? '?' + qs : ''));
  },

  acknowledge:   (id) => apiFetch(`/api/v1/alerts/${id}/acknowledge`, { method: 'PATCH' }),
  sendAlertNote: (id, body) => apiFetch(`/api/v1/alerts/${id}/note`, { method: 'PATCH', body: JSON.stringify(body) }),

  // GET /api/v1/incidents/recent?limit=
  recentIncidents(limit = 15) {
    return apiFetch(`/api/v1/incidents/recent?limit=${limit}`);
  },

  // GET /api/v1/dashboard/metrics?region=&severity=&days=
  metrics(params = {}) {
    const q = new URLSearchParams();
    if (params.region)   q.set('region',   params.region);
    if (params.severity) q.set('severity', params.severity);
    if (params.days)     q.set('days',     params.days);
    const qs = q.toString();
    return apiFetch('/api/v1/dashboard/metrics' + (qs ? '?' + qs : ''));
  },
};

// ── Route guard ───────────────────────────────────────────────────────────────
async function guardRoute(allowedRoles) {
  if (!Auth.isLoggedIn()) { window.location.href = 'login.html'; return false; }
  try {
    const me = await API.me();
    if (!allowedRoles.includes(me.role)) { window.location.href = 'login.html'; return false; }
    return me;
  } catch {
    Auth.clear();
    window.location.href = 'login.html';
    return false;
  }
}

function redirectByRole(role) {
  if (role === 'DOCTOR')       window.location.href = 'hospital.html';
  else if (role === 'OFFICER') window.location.href = 'dashboard.html';
  else if (role === 'ADMIN')   window.location.href = 'dashboard.html'; // ADMIN has sidebar to both
  else window.location.href = 'login.html';
}

function logout() { Auth.clear(); window.location.href = 'index.html'; }

// ── Toast ─────────────────────────────────────────────────────────────────────
function showToast(message, type = 'info', duration = 3500) {
  let c = document.getElementById('toast-container');
  if (!c) { c = document.createElement('div'); c.id = 'toast-container'; document.body.appendChild(c); }
  const icons = { success: '✓', error: '✕', info: 'ℹ', warning: '⚠' };
  const t = document.createElement('div');
  t.className = `toast ${type}`;
  t.innerHTML = `<span>${icons[type] || 'ℹ'}</span><span>${escapeHtml(message)}</span>`;
  c.appendChild(t);
  setTimeout(() => { t.style.opacity='0'; t.style.transition='opacity .3s'; setTimeout(() => t.remove(), 300); }, duration);
}

// ── Formatters ────────────────────────────────────────────────────────────────
function escapeHtml(str) {
  if (typeof str !== 'string') return String(str ?? '');
  return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

function formatCoords(lat, lng) {
  if (lat == null || lng == null) return '—';
  const latH = lat >= 0 ? 'N' : 'S';
  const lngH = lng >= 0 ? 'E' : 'W';
  return `${Math.abs(lat).toFixed(4)}° ${latH}, ${Math.abs(lng).toFixed(4)}° ${lngH}`;
}

function timeAgo(isoString) {
  if (!isoString) return '—';
  // Ensure UTC parsing even if "+00:00" suffix is absent
  const normalized = isoString.endsWith('Z') || isoString.includes('+') ? isoString : isoString + 'Z';
  const diff = (Date.now() - new Date(normalized).getTime()) / 1000;
  if (diff < 5)    return 'Just now';
  if (diff < 60)   return `${Math.floor(diff)}s ago`;
  if (diff < 3600) return `${Math.floor(diff/60)} min ago`;
  if (diff < 86400)return `${Math.floor(diff/3600)}h ago`;
  return new Date(normalized).toLocaleDateString('en-GB');
}

function formatNumber(n) {
  if (n == null) return '—';
  return Number(n).toLocaleString('en-GB');
}

function severityClass(sev) {
  if (sev === 'Fatal')   return 'badge-fatal';
  if (sev === 'Serious') return 'badge-serious';
  return 'badge-slight';
}

function severityColor(sev) {
  if (sev === 'Fatal')   return '#DC2626';
  if (sev === 'Serious') return '#D97706';
  return '#059669';
}

// ── Sidebar builder ───────────────────────────────────────────────────────────
function buildSidebar(activePage) {
  const role     = Auth.role;
  const name     = Auth.name || 'User';
  const initials = name.split(' ').map(n => n[0]).join('').substring(0,2).toUpperCase();
  const roleLabel = { DOCTOR:'ER Doctor', OFFICER:'Traffic Officer', ADMIN:'System Admin' }[role] || '';

  const NAV_ICONS = {
    hospital:  `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg>`,
    dashboard: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/></svg>`,
    report:    `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
  };

  const links = [];
  if (role === 'ADMIN' || role === 'DOCTOR')  links.push({ href:'hospital.html',  icon: NAV_ICONS.hospital,  label:'Live Feed',     page:'hospital'  });
  if (role === 'ADMIN' || role === 'OFFICER') links.push({ href:'dashboard.html', icon: NAV_ICONS.dashboard, label:'Traffic Intel', page:'dashboard' });
  if (role === 'ADMIN')                       links.push({ href:'report.html',    icon: NAV_ICONS.report,    label:'Incident Desk', page:'report'    });

  return `
  <div class="sidebar-backdrop" id="sidebar-backdrop" onclick="closeMobileSidebar()"></div>
  <aside class="sidebar" id="app-sidebar">
    <div class="sidebar-logo">
      <div class="sidebar-logo-icon">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#615FFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>
      </div>
      <span class="sidebar-logo-text">SERS</span>
    </div>
    <nav class="sidebar-nav">
      ${links.map(l => `
        <a href="${l.href}" onclick="closeMobileSidebar()" class="nav-item ${l.page===activePage?'active':''}">
          ${l.icon}<span>${l.label}</span>
        </a>`).join('')}
    </nav>
    <div class="sidebar-footer">
      <div class="user-chip">
        <div class="user-avatar">${initials}</div>
        <div class="user-info" style="flex:1;min-width:0">
          <div class="user-name">${escapeHtml(name)}</div>
          <div class="user-role">${roleLabel}</div>
        </div>
      </div>
      <button onclick="logout()" class="btn-signout">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>
        <span>Sign Out</span>
      </button>
    </div>
  </aside>`;
}

function toggleMobileSidebar() {
  const sb = document.getElementById('app-sidebar');
  const bd = document.getElementById('sidebar-backdrop');
  if (!sb) return;
  const open = sb.classList.toggle('mobile-open');
  if (bd) bd.classList.toggle('open', open);
}

function closeMobileSidebar() {
  const sb = document.getElementById('app-sidebar');
  const bd = document.getElementById('sidebar-backdrop');
  if (sb) sb.classList.remove('mobile-open');
  if (bd) bd.classList.remove('open');
}

window.addEventListener('resize', () => {
  if (window.innerWidth > 640) closeMobileSidebar();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeMobileSidebar();
});

// ── Shared UK Map Helpers (OpenStreetMap — locked to UK) ──────────────────────
const UK_BOUNDS     = [[49.85, -6.3], [58.75, 1.85]];
const UK_MAX_BOUNDS = [[49.2, -9.0],  [61.2,  2.8]];

function addUkTileLayer(leafletMap, minZoom = 5) {
  leafletMap.options.zoomSnap = 0.5;
  leafletMap.setMaxBounds(UK_MAX_BOUNDS);
  leafletMap.options.maxBoundsViscosity = 1.0;
  leafletMap.setMinZoom(minZoom);
  return L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    minZoom,
    maxZoom: 19,
    noWrap: true,
    attribution: '&copy; OpenStreetMap',
  }).addTo(leafletMap);
}

// ── SaaSly Scroll Reveal & Sticky Bar Helpers ─────────────────────────────────
function initScrollReveal(root = document) {
  const els = Array.from(root.querySelectorAll('.reveal'));
  if (!els.length) return;

  const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduced || typeof IntersectionObserver === 'undefined') {
    els.forEach(el => el.classList.add('is-visible'));
    return;
  }

  const obs = new IntersectionObserver((entries, observer) => {
    entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      const el    = entry.target;
      const delay = parseInt(el.dataset.delay || '0', 10);
      if (delay > 0) el.style.transitionDelay = `${delay}ms`;
      el.classList.add('is-visible');
      observer.unobserve(el);
    });
  }, { rootMargin: '0px 0px -50px 0px', threshold: 0.08 });

  els.forEach(el => obs.observe(el));
}

function initStickyBarElevation(selector) {
  const el = document.querySelector(selector);
  if (!el) return;
  const onScroll = () => el.classList.toggle('is-scrolled', window.scrollY > 16);
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}
