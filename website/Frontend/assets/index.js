/**
 * SERS — Home Portal
 * Reactive health check + UK map with incident pins.
 */

document.addEventListener('DOMContentLoaded', () => {

// ── Leaflet map ───────────────────────────────────────────────────────────────
const map = L.map('hero-map', {
  center: [54.2, -2.3], zoom: 6,
  zoomSnap: 0.25,
  maxBounds: UK_MAX_BOUNDS,
  maxBoundsViscosity: 1.0,
  zoomControl: false, scrollWheelZoom: false,
  dragging: false, touchZoom: false, doubleClickZoom: false,
  attributionControl: false,
});

addUkTileLayer(map, 5.75);
map.fitBounds(UK_BOUNDS, { padding: [14, 14] });

// Force tile render after layout settles and on viewport resize
setTimeout(() => { map.invalidateSize(); map.fitBounds(UK_BOUNDS, { padding: [14, 14] }); }, 150);
setTimeout(() => { map.invalidateSize(); map.fitBounds(UK_BOUNDS, { padding: [14, 14] }); }, 600);
window.addEventListener('resize', () => {
  map.invalidateSize();
  map.fitBounds(UK_BOUNDS, { padding: [14, 14] });
});

// Demo incident pins across UK
const DEMO = [
  { lat:51.5074, lng:-0.1278, sev:'Fatal'   },
  { lat:52.4862, lng:-1.8904, sev:'Serious' },
  { lat:53.4808, lng:-2.2426, sev:'Serious' },
  { lat:53.8008, lng:-1.5491, sev:'Slight'  },
  { lat:51.4545, lng:-2.5879, sev:'Slight'  },
  { lat:54.9783, lng:-1.6178, sev:'Serious' },
  { lat:51.7627, lng:-1.2203, sev:'Fatal'   },
  { lat:52.6369, lng:-1.1398, sev:'Slight'  },
  { lat:53.3811, lng:-1.4701, sev:'Serious' },
  { lat:55.8642, lng:-4.2518, sev:'Slight'  },
];

DEMO.forEach(d => {
  const col = d.sev === 'Fatal' ? '#DC2626' : d.sev === 'Serious' ? '#D97706' : '#059669';
  const r   = d.sev === 'Fatal' ? 9 : d.sev === 'Serious' ? 7 : 6;
  L.circleMarker([d.lat, d.lng], { radius: r, fillColor: col, color: '#FFFFFF', fillOpacity: .92, weight: 2 }).addTo(map);
  L.circleMarker([d.lat, d.lng], { radius: r+5, fillColor: 'transparent', color: col, fillOpacity: 0, weight: 1.5, opacity: .35 }).addTo(map);
});

// ── Health check ──────────────────────────────────────────────────────────────
const $dot      = document.getElementById('sys-dot');
const $status   = document.getElementById('sys-status-text');
const $latency  = document.getElementById('sys-latency');
const $statDot  = document.getElementById('stat-dot');
const $statText = document.getElementById('stat-label');
const $mlBadge  = document.getElementById('ml-badge');

async function checkHealth() {
  try {
    const t0  = performance.now();
    const res = await API.health();
    const ms  = Math.round(performance.now() - t0);
    const totalEl = document.getElementById('hero-total-incidents');
    if (totalEl && res.total_collisions != null) {
      totalEl.textContent = formatNumber(res.total_collisions);
    }
    res.model_loaded ? setOnline(ms) : setDegraded('ML Model Offline');
  } catch {
    setOffline();
  }
}

function setOnline(ms) {
  $dot.className       = 'pulse-dot green';
  $status.textContent  = 'System Operational';
  $status.style.color  = 'var(--text)';
  $latency.textContent = `${ms}ms`;
  $latency.style.color = 'var(--indigo)';
  if ($statDot)  $statDot.className    = 'pulse-dot green';
  if ($statText) $statText.textContent = '< 1s Triage Latency';
  if ($mlBadge)  { $mlBadge.textContent = 'Engine Active'; $mlBadge.className = 'badge badge-online'; }
}

function setDegraded(msg) {
  $dot.className       = 'pulse-dot amber';
  $status.textContent  = msg;
  $status.style.color  = 'var(--serious)';
  $latency.textContent = 'Degraded';
  if ($mlBadge) { $mlBadge.textContent = 'Model Offline'; $mlBadge.className = 'badge badge-serious'; }
}

function setOffline() {
  $dot.className       = 'pulse-dot red';
  $status.textContent  = 'System Offline';
  $status.style.color  = 'var(--fatal)';
  $latency.textContent = 'Unreachable';
  if ($statDot)  $statDot.className    = 'pulse-dot red';
  if ($statText) $statText.textContent = 'Offline';
  if ($mlBadge)  { $mlBadge.textContent = 'Offline'; $mlBadge.className = 'badge badge-offline'; }
}

checkHealth();
setInterval(checkHealth, 10_000);

// ── SaaSly Scroll Effects: Navbar morph + Scroll Reveal + Active Nav + Back-to-top ──
initScrollReveal();

const navWrap = document.querySelector('.nav-wrap');
if (navWrap) {
  const onNavScroll = () => navWrap.classList.toggle('scrolled', window.scrollY > 50);
  window.addEventListener('scroll', onNavScroll, { passive: true });
  onNavScroll();
}

// Highlight active section link in floating navbar as user scrolls
const navLinks = Array.from(document.querySelectorAll('.nav-links a[href^="#"]'));
const trackedSections = navLinks
  .map(a => ({ link: a, el: document.querySelector(a.getAttribute('href')) }))
  .filter(item => item.el);

if (trackedSections.length && typeof IntersectionObserver !== 'undefined') {
  const secObs = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      navLinks.forEach(a => a.classList.remove('active'));
      const match = trackedSections.find(s => s.el === entry.target);
      if (match) match.link.classList.add('active');
    });
  }, { threshold: 0.45 });
  trackedSections.forEach(s => secObs.observe(s.el));
}

// Smooth back-to-top click
const topBtn = document.querySelector('.top-btn');
if (topBtn) {
  topBtn.addEventListener('click', (e) => {
    e.preventDefault();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });
}

// Responsive mobile nav menu toggle
const navToggleBtn  = document.getElementById('nav-toggle-btn');
const mobileNavMenu = document.getElementById('mobile-nav-menu');
if (navToggleBtn && mobileNavMenu) {
  const closeMobileNav = () => {
    mobileNavMenu.classList.remove('open');
    navToggleBtn.setAttribute('aria-expanded', 'false');
  };
  navToggleBtn.addEventListener('click', () => {
    const isOpen = mobileNavMenu.classList.toggle('open');
    navToggleBtn.setAttribute('aria-expanded', String(isOpen));
  });
  mobileNavMenu.querySelectorAll('a').forEach(a => a.addEventListener('click', closeMobileNav));
  window.addEventListener('resize', () => { if (window.innerWidth > 900) closeMobileNav(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMobileNav(); });
}

}); // end DOMContentLoaded
