/**
 * SERS — Traffic Intelligence Dashboard
 * - Top: Embedded Dash STATS19 comprehensive analysis (historical + live)
 * - Bottom: Unified Live Operations KPIs, OpenStreetMap UK Map, and Recent Live Incidents
 * - Diff-checked polling prevents map/table flicker or page shaking
 */

let heatMap           = null;
let hotspotLayer      = null;
let liveLayer         = null;
let hospitalLayer     = null;
let showHospitals     = true;
let liveMarkersById   = new Map();
let activeIncidentId  = null;
let lastMetrics       = null;
let lastMetricsJson   = '';
let lastRecent        = [];
let lastRecentJson    = '';
let lastLiveCount     = null;

// ── Auto-resize embedded Dash analytics iframe without feedback loop ──────────
window.addEventListener('message', (e) => {
  if (e.data && e.data.type === 'sers-dash-height' && e.data.height) {
    const frame   = document.getElementById('dash-analytics-frame');
    const overlay = document.getElementById('dash-loading-overlay');
    const nextH   = Math.ceil(e.data.height);
    if (frame && Math.abs(parseInt(frame.style.height || '0', 10) - nextH) > 2) {
      frame.style.height = `${nextH}px`;
      if (heatMap) setTimeout(() => heatMap.invalidateSize(), 60);
    }
    if (overlay) overlay.classList.add('hidden');
  }
});

// ── Init ──────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  const user = await guardRoute(['OFFICER', 'ADMIN']);
  if (!user) return;
  document.getElementById('sidebar-mount').innerHTML = buildSidebar('dashboard');
  initStickyBarElevation('.dash-topbar');
  initScrollReveal();
  initDashFrame();
  initHeatmap();
  await Promise.all([loadMetrics(true), loadRecent(true)]);
  setInterval(pollLiveUpdates, 10000);
});

function initDashFrame() {
  const frame   = document.getElementById('dash-analytics-frame');
  const overlay = document.getElementById('dash-loading-overlay');
  if (!frame) return;
  frame.addEventListener('load', () => {
    setTimeout(() => { if (overlay) overlay.classList.add('hidden'); }, 600);
  });
  frame.src = `${API_BASE}/analytics/`;
}

// ── UK Map ────────────────────────────────────────────────────────────────────
function initHeatmap() {
  heatMap = L.map('heatmap', {
    center:[54.2, -2.3], zoom:5,
    zoomSnap: 0.5,
    maxBounds: UK_MAX_BOUNDS,
    maxBoundsViscosity: 1.0,
    zoomControl:true, attributionControl:false,
  });
  addUkTileLayer(heatMap, 5);
  heatMap.fitBounds(UK_BOUNDS, { padding: [10, 10] });
  hotspotLayer  = L.layerGroup().addTo(heatMap);
  liveLayer     = L.layerGroup().addTo(heatMap);
  hospitalLayer = L.layerGroup().addTo(heatMap);
  window.addEventListener('resize', () => { if (heatMap) heatMap.invalidateSize(); });
  setTimeout(() => { heatMap.invalidateSize(); heatMap.fitBounds(UK_BOUNDS, { padding: [10, 10] }); }, 150);
  setTimeout(() => heatMap.invalidateSize(), 500);
}

function reloadDashFrame() {
  const frame = document.getElementById('dash-analytics-frame');
  if (frame) frame.src = `${API_BASE}/analytics/?t=${Date.now()}`;
}

async function refreshAll() {
  await Promise.all([loadMetrics(true), loadRecent(true)]);
  reloadDashFrame();
  showToast('Dashboard synced with road_safety.db.', 'success');
}

async function pollLiveUpdates() {
  try {
    const prevCount = lastLiveCount;
    await Promise.all([loadMetrics(false), loadRecent(false)]);
    if (prevCount !== null && lastLiveCount !== null && lastLiveCount !== prevCount) {
      reloadDashFrame();
    }
  } catch {}
}

// ── Load metrics ──────────────────────────────────────────────────────────────
async function loadMetrics(forceRender = false) {
  try {
    const params = {
      region:   document.getElementById('filter-region').value   || '',
      severity: document.getElementById('filter-severity').value || '',
      days:     document.getElementById('filter-days').value     || 30,
    };
    const data = await API.metrics(params);
    const json = JSON.stringify(data);
    if (forceRender || json !== lastMetricsJson) {
      lastMetricsJson = json;
      lastMetrics     = data;
      renderMetrics(data);
    }
  } catch (err) {
    showToast('Failed to load metrics: ' + err.message, 'error');
  }
}

function applyFilters() { loadMetrics(true); }

// ── Load recent incidents ─────────────────────────────────────────────────────
async function loadRecent(forceRender = false) {
  try {
    const rows = await API.recentIncidents(15);
    const json = JSON.stringify(rows);
    if (forceRender || json !== lastRecentJson) {
      lastRecentJson = json;
      lastRecent     = rows;
      renderRecentTable(rows);
    }
  } catch (err) {
    console.error('[SERS] recent incidents error:', err);
  }
}

// ── Render metrics ────────────────────────────────────────────────────────────
function renderMetrics(data) {
  const { kpis, heatmap_points, live_points = [], hospitals = [], live_summary } = data;
  const lvTotal  = live_summary ? live_summary.total : 0;
  const lvSevere = live_summary ? (live_summary.fatal + live_summary.serious) : 0;

  // Live Operational KPIs
  document.getElementById('kpi-live-total').textContent  = formatNumber(lvTotal);
  document.getElementById('kpi-total').textContent       = formatNumber(kpis.total_collisions);
  document.getElementById('kpi-live-severe').textContent = formatNumber(lvSevere);
  document.getElementById('kpi-response').textContent    = `${kpis.avg_response_time_sec}s`;

  // Live badge
  lastLiveCount = lvTotal;
  const liveEl = document.getElementById('live-badge');
  if (liveEl) liveEl.textContent = `${lvTotal} live`;

  // Interactive UK Hotspot Circles + Live Incident Pins + Hospitals
  if (hotspotLayer)  hotspotLayer.clearLayers();
  if (liveLayer)     liveLayer.clearLayers();
  if (hospitalLayer) hospitalLayer.clearLayers();
  liveMarkersById.clear();

  (heatmap_points || []).slice(0, 350).forEach(p => {
    const [lat, lng, w, cnt] = p;
    const col = w >= 0.7 ? '#DC2626' : w >= 0.45 ? '#D97706' : '#615FFF';
    const r   = Math.max(4, Math.min(13, 4 + w * 8));
    L.circleMarker([lat, lng], {
      radius: r,
      fillColor: col,
      color: col,
      weight: 1,
      opacity: 0.75,
      fillOpacity: 0.35,
    })
      .bindTooltip(`${formatCoords(lat, lng)} · ${cnt || 1} collision${(cnt || 1) > 1 ? 's' : ''}`)
      .addTo(hotspotLayer);
  });

  live_points.forEach(pt => {
    const col = severityColor(pt.severity);
    const marker = L.circleMarker([pt.lat, pt.lng], {
      radius: 8,
      fillColor: col,
      color: '#FFFFFF',
      weight: 2.5,
      opacity: 1,
      fillOpacity: 0.95,
    })
      .bindPopup(
        `<b>Live Incident #${pt.id}</b><br>` +
        `Severity: <b style="color:${col}">${escapeHtml(pt.severity)}</b><br>` +
        `${escapeHtml(pt.road_type || '—')} · ${escapeHtml(pt.weather || '—')}`
      )
      .addTo(liveLayer);
    liveMarkersById.set(pt.id, marker);
  });

  const hospIcon = L.divIcon({
    className: '',
    html: `<div style="width:20px;height:20px;border-radius:6px;background:#FFFFFF;border:2px solid #615FFF;display:flex;align-items:center;justify-content:center;color:#615FFF;font-weight:800;font-size:11px;line-height:1;box-shadow:0 2px 6px rgba(16,24,40,.18)">H</div>`,
    iconSize: [20, 20],
    iconAnchor: [10, 10],
  });
  hospitals.forEach(h => {
    L.marker([h.lat, h.lng], { icon: hospIcon })
      .bindPopup(`<b>🏥 ${escapeHtml(h.name)}</b>${h.phone ? '<br>' + escapeHtml(h.phone) : ''}`)
      .addTo(hospitalLayer);
  });
  const hospBtn = document.getElementById('toggle-hospitals-btn');
  if (hospBtn) hospBtn.textContent = `🏥 Hospitals (${hospitals.length})`;
}

function toggleHospitalsLayer() {
  if (!heatMap || !hospitalLayer) return;
  showHospitals = !showHospitals;
  if (showHospitals) {
    hospitalLayer.addTo(heatMap);
  } else {
    heatMap.removeLayer(hospitalLayer);
  }
  const btn = document.getElementById('toggle-hospitals-btn');
  if (btn) btn.className = showHospitals ? 'btn btn-outline-cyan btn-sm' : 'btn btn-ghost btn-sm';
}

function resetMapView() {
  activeIncidentId = null;
  renderRecentTable(lastRecent);
  if (heatMap) heatMap.fitBounds(UK_BOUNDS, { padding: [10, 10] });
}

function focusIncidentOnMap(id, lat, lng) {
  if (!heatMap || lat == null || lng == null) return;
  activeIncidentId = id;
  renderRecentTable(lastRecent);
  const mapEl = document.getElementById('heatmap');
  if (mapEl) mapEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
  heatMap.invalidateSize();
  heatMap.setView([lat, lng], 12, { animate: true });
  const marker = liveMarkersById.get(id);
  if (marker) {
    setTimeout(() => marker.openPopup(), 250);
  } else {
    L.popup()
      .setLatLng([lat, lng])
      .setContent(`<b>Live Incident #${id}</b><br>${formatCoords(lat, lng)}`)
      .openOn(heatMap);
  }
}

// ── Recent incidents table ────────────────────────────────────────────────────
function renderRecentTable(rows) {
  const tbody = document.getElementById('recent-tbody');
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-dim);padding:24px">No live incidents yet</td></tr>`;
    return;
  }
  tbody.innerHTML = rows.map(r => `
    <tr class="incident-row ${r.id === activeIncidentId ? 'active-row' : ''}" onclick="focusIncidentOnMap(${r.id}, ${r.latitude}, ${r.longitude})" title="Click to zoom on map">
      <td><span class="mono" style="color:var(--cyan)">#${r.id}</span></td>
      <td><span class="mono" style="font-size:11px">${timeAgo(r.created_at)}</span></td>
      <td><span class="badge ${severityClass(r.severity)}">${r.severity}</span></td>
      <td><span class="mono">${r.confidence != null ? r.confidence.toFixed(1)+'%' : '—'}</span></td>
      <td style="color:var(--text-2)">${escapeHtml(r.road_type||'—')} / ${escapeHtml(r.weather||'—')} / ${r.speed_limit||'—'} mph</td>
      <td>${r.alert_status ? `<span class="badge ${r.alert_status==='NEW'?'badge-new':'badge-ack'}">${r.alert_status}</span>` : '<span style="color:var(--text-dim)">—</span>'}</td>
      <td style="color:var(--text-2);font-size:11px">${r.hospital_name ? escapeHtml(r.hospital_name) : '—'}</td>
    </tr>`).join('');
}

// ── Export ────────────────────────────────────────────────────────────────────
function exportReport() {
  if (!lastMetrics && !lastRecent.length) {
    showToast('No data to export yet.', 'warning'); return;
  }

  const rows = [
    ['# SERS Export', new Date().toISOString()],
    [],
    ['## KPIs'],
    ['Metric','Value'],
    ['Total Collisions', lastMetrics?.kpis?.total_collisions ?? '—'],
    ['Fatal Incidents',  lastMetrics?.kpis?.fatal_incidents  ?? '—'],
    ['Serious Incidents',lastMetrics?.kpis?.serious_incidents?? '—'],
    ['Avg Response (s)', lastMetrics?.kpis?.avg_response_time_sec ?? '—'],
    [],
    ['## Recent Live Incidents'],
    ['ID','Timestamp','Severity','Confidence','Road Type','Weather','Speed','Alert Status','Hospital'],
    ...lastRecent.map(r => [r.id, r.created_at||'', r.severity, r.confidence??'', r.road_type||'', r.weather||'', r.speed_limit||'', r.alert_status||'', r.hospital_name||'']),
  ];

  const csv = rows.map(r => r.map(c => `"${String(c).replace(/"/g,'""')}"`).join(',')).join('\n');
  const blob = new Blob([csv], { type:'text/csv' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `sers-report-${new Date().toISOString().slice(0,10)}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  showToast('CSV report downloaded.', 'success');
}
