/**
 * SERS — Incident Reporting & AI Assessment
 */

// ── Constants (declared before init to avoid TDZ ReferenceError) ──────────────
const PRESETS = [
  { name:'London',     lat:51.5074, lng:-0.1278 },
  { name:'Birmingham', lat:52.4862, lng:-1.8904 },
  { name:'Manchester', lat:53.4808, lng:-2.2426 },
  { name:'Leeds',      lat:53.8008, lng:-1.5491 },
  { name:'Bristol',    lat:51.4545, lng:-2.5879 },
  { name:'Sheffield',  lat:53.3811, lng:-1.4701 },
];

const WEATHER_TO_SURFACE = {
  Fine: 'Dry', Wind: 'Dry', Fog: 'Dry',
  Rain: 'Wet or damp', 'Heavy Rain': 'Wet or damp', Snow: 'Snow',
};

// ── State ─────────────────────────────────────────────────────────────────────
let map           = null;
let incidentMarker= null;
let hospitalMarker= null;
let routeLine     = null;
let selectedLat   = null;   // null means not set (0.0 is a valid coordinate!)
let selectedLng   = null;
let submitting       = false;
let confChart        = null;
let pageInited       = false;
let currentAlertInfo = null;
let resultTimers     = [];

function clearResultTimers() {
  resultTimers.forEach(t => clearTimeout(t));
  resultTimers = [];
}

// ── DOM helpers ───────────────────────────────────────────────────────────────
const $  = id => document.getElementById(id);
const PIN  = color => `<div style="width:16px;height:16px;border-radius:50%;background:${color};border:3px solid white;box-shadow:0 2px 8px rgba(16,24,40,.35)"></div>`;
const HOSP = `<div style="width:26px;height:26px;border-radius:7px;background:#FFFFFF;border:2.5px solid #615FFF;display:flex;align-items:center;justify-content:center;color:#615FFF;font-weight:800;font-size:13px;line-height:1;box-shadow:0 2px 8px rgba(16,24,40,.18)">H</div>`;

// ── Initialise on page load ───────────────────────────────────────────────────
(function tryInit() {
  const mapEl = document.getElementById('incident-map');
  if (!mapEl || typeof L === 'undefined') {
    // Leaflet not loaded yet — retry in 50ms
    setTimeout(tryInit, 50);
    return;
  }
  initPage();
})();

function initPage() {
  if (pageInited) return;
  pageInited = true;
  initStickyBarElevation('.page-header');
  initScrollReveal();
  initPresets();
  initMap();
  initWeatherSurface();
  initVehicleTwoWheeler();
  initTogglePills();
  initResetBtn();
  initForm();
  initNoteForm();
  initNavCleanup();
  restoreRecentAutoReload();
  checkReportHealth();
}

function initNavCleanup() {
  document.querySelectorAll('a[href]').forEach(a => {
    a.addEventListener('click', () => {
      try { sessionStorage.removeItem('sers_last_report'); } catch {}
    });
  });
}

async function checkReportHealth() {
  const sysBadge   = $('sys-badge');
  const sysText    = $('sys-badge-text');
  const sysDot     = $('sys-badge-dot');
  const modelBadge = $('model-badge');
  try {
    const res = await API.health();
    if (res.model_loaded) {
      if (sysBadge)   sysBadge.className = 'badge badge-online';
      if (sysDot)     sysDot.className   = 'pulse-dot green';
      if (sysText)    sysText.textContent = 'System Online';
      if (modelBadge) {
        modelBadge.className = 'badge badge-cyan';
        modelBadge.innerHTML = `<span class="pulse-dot cyan" style="width:5px;height:5px"></span> Model Ready`;
      }
    } else {
      if (modelBadge) {
        modelBadge.className = 'badge badge-serious';
        modelBadge.innerHTML = `<span class="pulse-dot amber" style="width:5px;height:5px"></span> Model Offline`;
      }
    }
  } catch {
    if (sysBadge)   sysBadge.className = 'badge badge-offline';
    if (sysDot)     sysDot.className   = 'pulse-dot red';
    if (sysText)    sysText.textContent = 'Offline';
    if (modelBadge) {
      modelBadge.className = 'badge badge-offline';
      modelBadge.innerHTML = `<span class="pulse-dot red" style="width:5px;height:5px"></span> Unreachable`;
    }
  }
}

// ── Map ───────────────────────────────────────────────────────────────────────
function initMap() {
  const mapEl = document.getElementById('incident-map');

  map = L.map(mapEl, {
    center: [54.2, -2.3], zoom: 5,
    zoomSnap: 0.5,
    maxBounds: UK_MAX_BOUNDS,
    maxBoundsViscosity: 1.0,
    attributionControl: false,
    zoomControl: true,
  });

  addUkTileLayer(map, 5);
  map.fitBounds(UK_BOUNDS, { padding: [10, 10] });

  // Multiple invalidateSize calls to guarantee tiles render
  setTimeout(() => { map.invalidateSize(); map.fitBounds(UK_BOUNDS, { padding: [10, 10] }); }, 100);
  setTimeout(() => map.invalidateSize(), 400);
  setTimeout(() => map.invalidateSize(), 800);
  window.addEventListener('resize', () => { if (map) map.invalidateSize(); });

  map.on('click', e => setLocation(
    parseFloat(e.latlng.lat.toFixed(6)),
    parseFloat(e.latlng.lng.toFixed(6))
  ));
}

function setLocation(lat, lng) {
  selectedLat = lat;
  selectedLng = lng;
  map.setView([lat, lng], 13);
  if (incidentMarker) incidentMarker.remove();
  incidentMarker = L.marker([lat, lng], {
    icon: L.divIcon({ className: '', html: PIN('#EF4444'), iconSize: [16,16], iconAnchor: [8,8] }),
  }).addTo(map).bindPopup(`<b>Incident Location</b><br>${formatCoords(lat, lng)}`);
  $('coord-display').textContent = formatCoords(lat, lng);
  $('coord-badge').classList.remove('hidden');
}

// ── UK presets ────────────────────────────────────────────────────────────────
function initPresets() {
  const container = $('preset-chips');
  if (!container) return;
  container.innerHTML = '';
  PRESETS.forEach(p => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn btn-ghost btn-sm';
    btn.textContent = p.name;
    btn.style.cssText = 'font-size:11px;padding:5px 11px;min-height:26px';
    btn.addEventListener('click', () => setLocation(p.lat, p.lng));
    container.appendChild(btn);
  });
}

// ── Weather → road surface auto-sync ─────────────────────────────────────────
function initWeatherSurface() {
  $('weather').addEventListener('change', function () {
    const inferred = WEATHER_TO_SURFACE[this.value];
    if (inferred) $('road_surface_conditions').value = inferred;
  });
}

// ── Vehicle type → two-wheeler pill auto-sync ────────────────────────────────
function initVehicleTwoWheeler() {
  $('vehicle_type').addEventListener('change', function () {
    const isTwoWheeler = this.value === 'Motorcycle' || this.value === 'Bicycle';
    const pill = document.querySelector('.toggle-pill[data-field="has_two_wheeler"]');
    const inp  = $('has_two_wheeler');
    if (pill) pill.classList.toggle('active', isTwoWheeler);
    if (inp)  inp.value = isTwoWheeler.toString();
  });
}

// ── Toggle pills ──────────────────────────────────────────────────────────────
function initTogglePills() {
  document.querySelectorAll('.toggle-pill').forEach(pill => {
    pill.addEventListener('click', () => {
      const active = pill.classList.toggle('active');
      const inp = $(pill.dataset.field);
      if (inp) inp.value = active.toString();
    });
  });
}

// ── Reset ─────────────────────────────────────────────────────────────────────
function initResetBtn() {
  $('reset-btn').addEventListener('click', () => {
    clearResultTimers();
    try { sessionStorage.removeItem('sers_last_report'); } catch {}
    selectedLat = selectedLng = null;
    [incidentMarker, hospitalMarker, routeLine].forEach(l => { if (l) l.remove(); });
    incidentMarker = hospitalMarker = routeLine = null;
    $('coord-display').textContent = 'No location selected — click on the map';
    $('coord-badge').classList.add('hidden');
    $('report-form').reset();
    document.querySelectorAll('.toggle-pill').forEach(p => {
      p.classList.remove('active');
    });
    ['has_pedestrian','any_overturned','any_left_road','has_two_wheeler']
      .forEach(id => { $( id).value = 'false'; });
    $('ai-idle').classList.remove('hidden');
    $('ai-result').classList.add('hidden');
    $('hospital-info').classList.add('hidden');
    currentAlertInfo = null;
    if ($('alert-note-input')) $('alert-note-input').value = '';
    if ($('alert-note-status')) {
      $('alert-note-status').textContent = 'Optional · Sent directly to alerted hospital';
      $('alert-note-status').style.color = 'var(--text-dim)';
    }
    $('step-logged').querySelector('.step-text').textContent = 'Incident registered in system';
    $('step-ai').querySelector('.step-text').textContent     = 'ML Model prediction complete';
    $('step-alert').querySelector('.step-text').textContent  = 'Hospital alert dispatched';
    ['step-logged','step-ai','step-alert'].forEach(id => $(id).classList.remove('done','error'));
    if (map) { map.fitBounds(UK_BOUNDS, { padding: [14, 14] }); setTimeout(() => map.invalidateSize(), 50); }
  });
}

// ── Confidence donut ──────────────────────────────────────────────────────────
function drawConfidence(value, color) {
  if (confChart) confChart.destroy();
  confChart = new Chart($('conf-chart').getContext('2d'), {
    type: 'doughnut',
    data: { datasets: [{ data: [value, 100 - value], backgroundColor: [color, '#E5E7EB'], borderWidth: 0 }] },
    options: { cutout: '76%', plugins: { tooltip: { enabled: false }, legend: { display: false } }, animation: { duration: 600 } },
  });
}

// ── Form submit (type="button" + form guard so browser can never reload) ───────
async function handleReportSubmit(e) {
  if (e) {
    e.preventDefault();
    e.stopPropagation();
  }
  if (submitting) return;

  // Prime Meridian fix: null check not falsy check
  if (selectedLat === null || selectedLng === null) {
    showToast('Pin a location on the map first.', 'error');
    return;
  }

  clearResultTimers();
  [hospitalMarker, routeLine].forEach(l => { if (l) l.remove(); });
  hospitalMarker = routeLine = null;
  submitting = true;
  const btn = $('submit-btn');
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner" style="border-top-color:#fff"></span> Running Assessment…`;

  $('ai-idle').classList.add('hidden');
  $('ai-result').classList.remove('hidden');
  $('hospital-info').classList.add('hidden');
  $('hospital-name').textContent = '—';
  currentAlertInfo = null;
  if ($('alert-note-input')) $('alert-note-input').value = '';
  if ($('alert-note-status')) {
    $('alert-note-status').textContent = 'Optional · Sent directly to alerted hospital';
    $('alert-note-status').style.color = 'var(--text-dim)';
  }
  $('step-logged').querySelector('.step-text').textContent = 'Registering incident…';
  $('step-ai').querySelector('.step-text').textContent     = 'ML Model prediction complete';
  $('step-alert').querySelector('.step-text').textContent  = 'Hospital alert dispatched';
  ['step-logged','step-ai','step-alert'].forEach(id => {
    $(id).classList.remove('done','error');
  });

  const parsedAge = parseFloat($('mean_casualty_age').value);
  const parsedCc  = parseFloat($('max_engine_cc').value);

  const payload = {
    latitude:               selectedLat,
    longitude:              selectedLng,
    weather:                $('weather').value,
    light:                  $('light').value,
    road_type:              $('road_type').value,
    speed_limit:            parseInt($('speed_limit').value, 10),
    vehicle_type:           $('vehicle_type').value,
    number_of_vehicles:     parseInt($('num_vehicles').value, 10),
    road_surface_conditions:$('road_surface_conditions').value || null,
    urban_or_rural_area:    $('urban_or_rural_area').value,
    has_pedestrian:         $('has_pedestrian').value === 'true',
    any_overturned:         $('any_overturned').value  === 'true',
    any_left_road:          $('any_left_road').value   === 'true',
    has_two_wheeler:        $('has_two_wheeler').value === 'true',
    mean_casualty_age:      Number.isNaN(parsedAge) ? 35 : parsedAge,
    max_engine_cc:          Number.isNaN(parsedCc)  ? 1600 : parsedCc,
    did_police_officer_attend_scene_of_accident: $('did_police_officer_attend_scene_of_accident').value,
    junction_detail:        $('junction_detail').value,
  };

  try {
    const res = await API.report(payload);
    try {
      sessionStorage.setItem('sers_last_report', JSON.stringify({
        payload, lat: selectedLat, lng: selectedLng, res, ts: Date.now(),
      }));
    } catch {}
    renderResult(res);
  } catch (err) {
    ['step-logged','step-ai','step-alert'].forEach(id => $(id).classList.add('error'));
    showToast('Error: ' + err.message, 'error');
  } finally {
    submitting = false;
    btn.disabled = false;
    btn.innerHTML = `
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <circle cx="12" cy="12" r="10"/><polyline points="12 8 12 12 14 14"/>
      </svg> Submit Incident Report`;
  }
}

function initForm() {
  $('report-form').addEventListener('submit', handleReportSubmit);
  $('submit-btn').addEventListener('click', handleReportSubmit);
}

// ── Render result ─────────────────────────────────────────────────────────────
function renderResult(res) {
  const sev  = res.predicted_severity;
  const conf = res.confidence_score;

  // Banner
  $('result-banner').className = 'result-banner ' + sev.toLowerCase();
  $('result-severity-text').textContent =
    sev === 'Fatal'   ? '⚠ FATAL COLLISION'   :
    sev === 'Serious' ? '⚡ SERIOUS COLLISION' : '✓ SLIGHT COLLISION';

  // Confidence ring
  const ringColor = { Fatal:'#DC2626', Serious:'#D97706', Slight:'#059669' }[sev] || '#059669';
  drawConfidence(conf, ringColor);
  $('conf-value').textContent = `${conf}%`;
  $('conf-value').style.color = ringColor;
  $('infer-time').textContent = `${res.inference_time_ms.toFixed(0)}ms`;

  // Probability bars
  const p = res.probabilities || {};
  [['prob-slight','bar-slight',p.Slight||0],
   ['prob-serious','bar-serious',p.Serious||0],
   ['prob-fatal','bar-fatal',p.Fatal||0]].forEach(([tid,bid,val]) => {
    $(tid).textContent = `${val}%`;
    requestAnimationFrame(() => { $(bid).style.width = `${val}%`; });
  });

  // Step 1 — logged
  $(  'step-logged').classList.add('done');
  $('step-logged').querySelector('.step-text').textContent = `Incident #${res.incident_id} logged`;

  // Step 2 — AI
  resultTimers.push(setTimeout(() => $('step-ai').classList.add('done'), 350));

  // Step 3 — alert / hospital
  currentAlertInfo = res.alert_info || null;
  if (res.alert_info) {
    const ai = res.alert_info;
    resultTimers.push(setTimeout(() => {
      $('step-alert').classList.add('done');
      $('step-alert').querySelector('.step-text').textContent =
        `Alert → ${ai.hospital_name} (${ai.distance_km} km, ETA ${ai.eta_minutes} min)`;
      $('hospital-name').textContent  = ai.hospital_name;
      $('hospital-phone').textContent = ai.contact_phone || '—';
      $('hospital-dist').textContent  = `${ai.distance_km} km`;
      $('hospital-eta').textContent   = `${ai.eta_minutes} min`;
      if (ai.note && $('alert-note-input')) {
        $('alert-note-input').value = ai.note;
        if ($('alert-note-status')) {
          $('alert-note-status').textContent = `✓ Note saved for ${ai.hospital_name}`;
          $('alert-note-status').style.color = 'var(--slight)';
        }
      }
      $('hospital-info').classList.remove('hidden');

      // Plot hospital & route
      if (ai.hospital_lat != null && ai.hospital_lng != null) {
        if (hospitalMarker) hospitalMarker.remove();
        if (routeLine)      routeLine.remove();

        hospitalMarker = L.marker([ai.hospital_lat, ai.hospital_lng], {
          icon: L.divIcon({ className:'', html: HOSP, iconSize:[26,26], iconAnchor:[13,13] }),
        }).addTo(map).bindPopup(`<b>${escapeHtml(ai.hospital_name)}</b><br>${escapeHtml(ai.contact_phone || '')}`);

        routeLine = L.polyline(
          [[selectedLat, selectedLng],[ai.hospital_lat, ai.hospital_lng]],
          { color:'#615FFF', weight:3, dashArray:'6 4', opacity:.85 }
        ).addTo(map);

        map.fitBounds(routeLine.getBounds(), { padding:[50, 50] });
      }
    }, 700));
  } else {
    $('step-alert').querySelector('.step-text').textContent = 'No alert needed (Slight severity)';
    $('hospital-name').textContent = 'N/A';
    $('hospital-info').classList.add('hidden');
    resultTimers.push(setTimeout(() => $('step-alert').classList.add('done'), 700));
  }

  const toastType = { Fatal:'error', Serious:'warning', Slight:'success' }[sev] || 'info';
  showToast(`Assessment: ${sev} severity (${conf}% confidence)`, toastType);
}

// ── Optional Emergency Note for Serious / Fatal alerts ────────────────────────
function initNoteForm() {
  const btn = $('send-note-btn');
  if (!btn) return;
  btn.addEventListener('click', async () => {
    if (!currentAlertInfo || !currentAlertInfo.alert_id) return;
    const inputEl  = $('alert-note-input');
    const statusEl = $('alert-note-status');
    const noteText = (inputEl ? inputEl.value : '').trim();

    if (!noteText) {
      showToast('Write a short note first or leave it empty if none is needed.', 'warning');
      return;
    }

    btn.disabled = true;
    btn.textContent = 'Sending…';
    try {
      await API.sendAlertNote(currentAlertInfo.alert_id, {
        note:       noteText,
        note_token: currentAlertInfo.note_token || '',
      });
      currentAlertInfo.note = noteText;
      if (statusEl) {
        statusEl.textContent = `✓ Note sent to ${currentAlertInfo.hospital_name}`;
        statusEl.style.color = 'var(--slight)';
      }
      showToast('Emergency note sent to hospital.', 'success');
    } catch (err) {
      showToast('Failed to send note: ' + err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Update Note';
    }
  });
}

// ── Restore ONLY if IDE/Live-Server auto-reloaded right after submit (< 5s) ───
// Leaving the page or manually refreshing later always starts completely fresh.
function restoreRecentAutoReload() {
  let saved = null;
  try {
    const raw = sessionStorage.getItem('sers_last_report');
    sessionStorage.removeItem('sers_last_report');
    if (raw) saved = JSON.parse(raw);
  } catch {
    return;
  }
  if (!saved || !saved.res || !saved.ts) return;

  const nav = performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
  const isReload = nav ? nav.type === 'reload' : false;
  const ageMs = Date.now() - saved.ts;
  if (!isReload || ageMs > 5000) return;

  const p = saved.payload || {};
  if (saved.lat != null && saved.lng != null) {
    setLocation(saved.lat, saved.lng);
  }
  [
    'weather', 'light', 'road_type', 'speed_limit', 'vehicle_type',
    'road_surface_conditions', 'urban_or_rural_area',
    'mean_casualty_age', 'max_engine_cc',
    'did_police_officer_attend_scene_of_accident', 'junction_detail',
  ].forEach(id => {
    if (p[id] != null && $(id)) $(id).value = String(p[id]);
  });
  if (p.number_of_vehicles != null && $('num_vehicles')) {
    $('num_vehicles').value = String(p.number_of_vehicles);
  }
  ['has_pedestrian', 'any_overturned', 'any_left_road', 'has_two_wheeler'].forEach(field => {
    const val  = Boolean(p[field]);
    const pill = document.querySelector(`.toggle-pill[data-field="${field}"]`);
    const inp  = $(field);
    if (pill) pill.classList.toggle('active', val);
    if (inp)  inp.value = val.toString();
  });

  $('ai-idle').classList.add('hidden');
  $('ai-result').classList.remove('hidden');
  renderResult(saved.res);
}
