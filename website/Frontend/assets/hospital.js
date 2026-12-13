/**
 * SERS — Hospital Live Emergency Feed
 * - Feed filters (status tabs + severity)
 * - Scroll-position-preserving 3s poll
 * - New alert beep + toast
 * - Detail map with both markers + route polyline
 * - acknowledged_by display
 */

let detailMap         = null;
let selectedId        = null;
let lastMapAlertId    = null;
let alerts            = [];
let knownNewIds       = new Set();
let knownNotes        = new Map();
let muteAudio         = false;
let statusFilter      = '';    // '' | 'NEW' | 'ACKNOWLEDGED'
let severityFilter    = '';    // '' | 'Fatal' | 'Serious'
let firstAlertLoad    = true;

// ── Audio beep ────────────────────────────────────────────────────────────────
function playBeep() {
  if (muteAudio) return;
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain); gain.connect(ctx.destination);
    osc.frequency.value = 880; osc.type = 'sine';
    gain.gain.setValueAtTime(.3, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(.001, ctx.currentTime + .4);
    osc.start(); osc.stop(ctx.currentTime + .4);
  } catch {}
}

// ── Init ──────────────────────────────────────────────────────────────────────
(async () => {
  const user = await guardRoute(['DOCTOR', 'ADMIN']);
  if (!user) return;

  document.getElementById('sidebar-mount').innerHTML = buildSidebar('hospital');
  document.getElementById('detail-topbar-name').textContent =
    user.hospital_id ? 'Assigned Hospital' : 'All Hospitals';

  loadAlerts();
  setInterval(loadAlerts, 3000);
  window.addEventListener('resize', () => { if (detailMap) detailMap.invalidateSize(); });
})();

// ── Filter tabs ───────────────────────────────────────────────────────────────
document.querySelectorAll('[data-status-filter]').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('[data-status-filter]').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    statusFilter = btn.dataset.statusFilter;
    loadAlerts();
  });
});

document.querySelectorAll('[data-sev-filter]').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('[data-sev-filter]').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    severityFilter = btn.dataset.sevFilter;
    loadAlerts();
  });
});

document.getElementById('mute-btn')?.addEventListener('click', function() {
  muteAudio = !muteAudio;
  this.textContent = muteAudio ? '🔇 Muted' : '🔔 Sound';
  this.className   = muteAudio ? 'btn btn-ghost btn-sm' : 'btn btn-outline-cyan btn-sm';
});

// ── Load alerts ───────────────────────────────────────────────────────────────
async function loadAlerts() {
  try {
    const params = { limit: 100 };
    if (statusFilter)   params.status   = statusFilter;
    if (severityFilter) params.severity = severityFilter;
    const data = await API.alerts(params);

    // Detect new NEW alerts & newly arrived/updated reporter notes (skip on initial load)
    const newIds   = new Set(data.filter(a => a.status === 'NEW').map(a => a.id));
    const nextNotes = new Map(data.map(a => [a.id, a.note || '']));

    if (!firstAlertLoad) {
      let alerted = false;
      newIds.forEach(id => {
        if (!knownNewIds.has(id) && !alerted) {
          alerted = true;
          playBeep();
          showToast('⚠ New emergency alert received', 'error', 4000);
        }
      });

      data.forEach(a => {
        const prevNote = knownNotes.get(a.id) ?? '';
        const curNote  = a.note || '';
        if (curNote && curNote !== prevNote) {
          if (!alerted) playBeep();
          const preview = curNote.length > 55 ? curNote.slice(0, 55) + '…' : curNote;
          showToast(`💬 Note added on Alert #${a.id}: ${preview}`, 'info', 5000);
        }
      });
    }
    firstAlertLoad = false;
    knownNewIds = newIds;
    knownNotes  = nextNotes;

    // Preserve scroll position
    const feedEl    = document.getElementById('feed-list');
    const scrollTop = feedEl.scrollTop;
    alerts = data;
    renderFeed(alerts);
    feedEl.scrollTop = scrollTop;

    // If selected alert changed status, re-render detail
    if (selectedId) {
      const updated = alerts.find(a => a.id === selectedId);
      if (updated) renderDetail(updated);
    }

    document.getElementById('feed-subtitle').textContent =
      `${data.length} alert${data.length !== 1 ? 's' : ''} · ${data.filter(a => a.status==='NEW').length} new`;
  } catch (err) {
    console.error('[SERS] alerts poll error:', err);
  }
}

// ── Render feed ───────────────────────────────────────────────────────────────
function renderFeed(list) {
  const el = document.getElementById('feed-list');
  if (!list.length) {
    el.innerHTML = `
      <div style="display:flex;flex-direction:column;align-items:center;justify-content:center;padding:48px 24px;gap:12px;color:var(--text-dim);text-align:center">
        <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>
        <div style="font-weight:600;color:var(--text-muted)">No active alerts</div>
        <div style="font-size:12px">System is monitoring — alerts appear instantly</div>
      </div>`;
    return;
  }

  el.innerHTML = list.map(a => {
    const inc  = a.incident || {};
    const sev  = inc.severity || '';
    const isNew = a.status === 'NEW';
    const sel   = a.id === selectedId;

    return `
    <div class="alert-item ${sev.toLowerCase()}-item ${sel ? 'selected' : ''}" onclick="selectAlert(${a.id})">
      <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px;margin-bottom:8px">
        <div>
          <div style="font-size:13px;font-weight:700;color:var(--text)">${escapeHtml(inc.road_type || 'Unknown Road')}</div>
          <div class="coords" style="font-size:10px;color:var(--text-dim);margin-top:2px">${formatCoords(inc.latitude, inc.longitude)}</div>
        </div>
        <div style="display:flex;align-items:center;gap:4px;flex-shrink:0">
          ${isNew ? `<span class="badge badge-new"><span class="pulse-dot red" style="width:5px;height:5px"></span> NEW</span>` : `<span class="badge badge-ack">ACK</span>`}
          <span class="badge ${severityClass(sev)}">${sev}</span>
        </div>
      </div>
      <div style="display:flex;gap:12px;font-size:11px;color:var(--text-dim);flex-wrap:wrap">
        <span>📍 ${a.distance_km != null ? a.distance_km + ' km' : '—'}</span>
        <span>⏱ ${timeAgo(a.sent_at)}</span>
        ${a.hospital ? `<span>🏥 ${escapeHtml(a.hospital.name)}</span>` : ''}
        ${a.note ? `<span style="color:var(--cyan);font-weight:600">💬 Note</span>` : ''}
      </div>
    </div>`;
  }).join('');
}

// ── Select alert ──────────────────────────────────────────────────────────────
function selectAlert(id) {
  selectedId = id;
  const a = alerts.find(x => x.id === id);
  if (!a) return;
  renderFeed(alerts);  // re-render to show selection highlight
  renderDetail(a);
  if (window.innerWidth <= 900) {
    const dp = document.getElementById('detail-panel');
    if (dp) dp.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

function renderDetail(a) {
  const inc  = a.incident || {};
  const hosp = a.hospital || {};

  document.getElementById('no-selection').classList.add('hidden');
  const content = document.getElementById('detail-content');
  content.classList.remove('hidden');
  // Trigger map resize now that the container is visible
  if (detailMap) setTimeout(() => detailMap.invalidateSize(), 80);

  document.getElementById('detail-topbar-title').textContent = `${inc.severity || ''} Incident · Alert #${a.id}`;
  document.getElementById('eta-value').textContent = `${a.eta_minutes ?? '—'} mins · ${a.distance_km ?? '—'} km`;
  document.getElementById('detail-conf').textContent = inc.confidence != null ? `${inc.confidence}%` : '—';

  const noteBox  = document.getElementById('detail-note-box');
  const noteText = document.getElementById('detail-note-text');
  if (noteBox && noteText) {
    if (a.note) {
      noteText.textContent = a.note;
      noteBox.classList.remove('hidden');
    } else {
      noteText.textContent = '';
      noteBox.classList.add('hidden');
    }
  }

  // Info grid
  document.getElementById('detail-info-grid').innerHTML = [
    { label:'Weather',  value: inc.weather     || '—' },
    { label:'Light',    value: inc.light        || '—' },
    { label:'Road',     value: inc.road_type    || '—' },
    { label:'Vehicle',  value: inc.vehicle_type || '—' },
    { label:'Speed',    value: inc.speed_limit  ? `${inc.speed_limit} mph` : '—' },
    { label:'Hospital', value: hosp.name        || '—' },
    { label:'Phone',    value: hosp.contact_phone ? `<a href="tel:${hosp.contact_phone}" style="color:var(--cyan)">${hosp.contact_phone}</a>` : '—' },
    { label:'Location', value: `<span class="coords">${formatCoords(inc.latitude, inc.longitude)}</span>` },
  ].map(({label, value}) => `
    <div>
      <div style="font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--text-dim);margin-bottom:3px">${label}</div>
      <div style="font-size:13px;font-weight:600;color:var(--text-2)">${value}</div>
    </div>`).join('');

  // Ack button
  const ackBtn = document.getElementById('ack-btn');
  if (a.status === 'ACKNOWLEDGED') {
    ackBtn.className = 'btn btn-success btn-lg w-full';
    ackBtn.style.opacity = '.55';
    ackBtn.style.cursor  = 'default';
    ackBtn.disabled = true;
    ackBtn.innerHTML = `✓ ER Prepared${a.acknowledged_by ? ' by ' + escapeHtml(a.acknowledged_by) : ''} · ${timeAgo(a.acknowledged_at)}`;
  } else {
    ackBtn.className = 'btn btn-success btn-lg w-full';
    ackBtn.style.opacity = '1';
    ackBtn.style.cursor  = '';
    ackBtn.disabled = false;
    ackBtn.innerHTML = `
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>
      </svg> Confirm Receipt &amp; Prepare Emergency Room`;
  }

  if (lastMapAlertId !== a.id) {
    lastMapAlertId = a.id;
    renderDetailMap(a);
  }
}

// ── Detail map ────────────────────────────────────────────────────────────────
function renderDetailMap(a) {
  const inc  = a.incident || {};
  const hosp = a.hospital || {};
  if (inc.latitude == null || inc.longitude == null) return;

  if (!detailMap) {
    detailMap = L.map('detail-map', {
      zoomControl:true, attributionControl:false,
      zoomSnap: 0.25,
      maxBounds: UK_MAX_BOUNDS,
      maxBoundsViscosity: 1.0,
    });
    addUkTileLayer(detailMap, 5.25);
  }

  // Fix half-gray tiles on first show — call after container becomes visible
  setTimeout(() => detailMap.invalidateSize(), 100);
  setTimeout(() => detailMap.invalidateSize(), 400);

  // Clear old layers
  detailMap.eachLayer(l => { if (l instanceof L.Marker || l instanceof L.Polyline) l.remove(); });

  // Incident marker
  const incMarker = L.marker([inc.latitude, inc.longitude], {
    icon: L.divIcon({ className:'', html:`<div style="width:18px;height:18px;border-radius:50%;background:#DC2626;border:3px solid #fff;box-shadow:0 2px 8px rgba(16,24,40,.35)"></div>`, iconSize:[18,18], iconAnchor:[9,9] })
  }).addTo(detailMap).bindPopup(`<b>${inc.severity} Collision</b><br>${formatCoords(inc.latitude,inc.longitude)}`);

  // Hospital marker
  if (hosp.latitude != null && hosp.longitude != null) {
    L.marker([hosp.latitude, hosp.longitude], {
      icon: L.divIcon({ className:'', html:`<div style="width:26px;height:26px;border-radius:7px;background:#FFFFFF;border:2.5px solid #615FFF;display:flex;align-items:center;justify-content:center;color:#615FFF;font-weight:800;font-size:13px;box-shadow:0 2px 8px rgba(16,24,40,.18)">H</div>`, iconSize:[26,26], iconAnchor:[13,13] })
    }).addTo(detailMap).bindPopup(`<b>${escapeHtml(hosp.name||'')}</b>${hosp.contact_phone?'<br>'+hosp.contact_phone:''}`);

    const route = L.polyline(
      [[inc.latitude,inc.longitude],[hosp.latitude,hosp.longitude]],
      { color:'#615FFF', weight:3, dashArray:'6 4', opacity:.85 }
    ).addTo(detailMap);

    detailMap.fitBounds(route.getBounds(), { padding:[36,36] });
  } else {
    detailMap.setView([inc.latitude, inc.longitude], 12);
  }
}

// ── Acknowledge ───────────────────────────────────────────────────────────────
async function acknowledgeSelected() {
  if (!selectedId) return;
  const btn = document.getElementById('ack-btn');
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner"></span> Sending…`;
  try {
    await API.acknowledge(selectedId);
    showToast('Emergency room prepared. Alert acknowledged.', 'success');
    await loadAlerts();
  } catch (err) {
    showToast('Error: ' + err.message, 'error');
    btn.disabled = false;
    btn.innerHTML = `
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>
      </svg> Confirm Receipt &amp; Prepare Emergency Room`;
  }
}
