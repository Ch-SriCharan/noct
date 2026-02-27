/* ─────────────────────────────────────────────────────
   Patient Follow-up Agent · Dashboard App Logic
   ───────────────────────────────────────────────────── */

// Auto-detect API base: use same origin when served via FastAPI (port 8000),
// otherwise point to the FastAPI server for Live Server / direct file access.
const API = (window.location.port === '8000' || window.location.protocol === 'file:')
    ? ''
    : 'http://localhost:8000';

// Cache of patients fetched: id -> patient object
const _patientCache = {};

/* ── Utilities ─────────────────────────────────────── */

function toast(msg, type = 'success', duration = 4000) {
    const icons = { success: '✅', error: '❌', warning: '⚠️', info: 'ℹ️' };
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.innerHTML = `<span class="toast-icon">${icons[type] || '💬'}</span><span>${msg}</span>`;
    document.getElementById('toast-container').appendChild(el);
    setTimeout(() => {
        el.style.animation = 'fadeOut 0.3s forwards';
        setTimeout(() => el.remove(), 300);
    }, duration);
}

async function apiFetch(path, opts = {}) {
    const res = await fetch(API + path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.detail || 'API error'), { status: res.status, data });
    return data;
}

function fmtDate(d) {
    if (!d) return '—';
    return new Date(d).toLocaleString('en-US', {
        month: 'short', day: 'numeric', year: 'numeric',
        hour: '2-digit', minute: '2-digit'
    });
}

function fmtDateOnly(d) {
    if (!d) return '—';
    return new Date(d + 'T00:00:00').toLocaleDateString('en-US', {
        month: 'short', day: 'numeric', year: 'numeric'
    });
}

function riskBadge(risk) {
    if (!risk) return '<span class="badge badge-neutral">—</span>';
    const map = {
        green: { cls: 'badge-green', dot: '🟢', label: 'Green' },
        yellow: { cls: 'badge-yellow', dot: '🟡', label: 'Yellow' },
        red: { cls: 'badge-red', dot: '🔴', label: 'Red' },
    };
    const m = map[risk] || { cls: 'badge-neutral', dot: '⬜', label: risk };
    return `<span class="badge ${m.cls}">${m.dot} ${m.label}</span>`;
}

function timelineDotClass(risk) {
    if (!risk) return 'neutral';
    return risk;
}

function timelineDotEmoji(risk) {
    if (risk === 'green') return '🟢';
    if (risk === 'yellow') return '🟡';
    if (risk === 'red') return '🔴';
    return '📋';
}

/* ── Page navigation ───────────────────────────────── */

const pages = ['dashboard', 'patients', 'alerts', 'simulate', 'scheduler', 'addpatient'];

function switchPage(name) {
    pages.forEach(p => {
        document.getElementById(`page-${p}`).classList.toggle('active', p === name);
        const nav = document.getElementById(`nav-${p}`);
        if (nav) nav.classList.toggle('active', p === name);
    });

    // Load data on demand
    if (name === 'dashboard') loadDashboard();
    if (name === 'patients') loadPatients();
    if (name === 'alerts') loadAlerts();
    if (name === 'scheduler') loadJobs();
}

/* ── Health check ──────────────────────────────────── */

async function checkHealth() {
    try {
        const data = await apiFetch('/health');
        document.getElementById('api-status-dot').className = 'status-dot';
        document.getElementById('api-status-text').textContent = 'API Online';
    } catch {
        document.getElementById('api-status-dot').className = 'status-dot offline';
        document.getElementById('api-status-text').textContent = 'API Offline';
    }
}

/* ── Dashboard ─────────────────────────────────────── */

async function loadDashboard() {
    await Promise.all([loadDashboardStats(), loadDashboardPatients(), loadDashboardAlerts()]);
}

async function loadDashboardStats() {
    try {
        const [patients, alerts] = await Promise.all([
            apiFetch('/patients'),
            apiFetch('/alerts'),
        ]);

        const green = patients.filter(p => p.latest_risk_level === 'green').length;
        const yellow = patients.filter(p => p.latest_risk_level === 'yellow').length;
        const red = patients.filter(p => p.latest_risk_level === 'red').length;

        document.getElementById('stat-total').textContent = patients.length;
        document.getElementById('stat-green').textContent = green;
        document.getElementById('stat-yellow').textContent = yellow;
        document.getElementById('stat-red').textContent = alerts.length;

        // Alert badge
        const badge = document.getElementById('alert-badge');
        if (alerts.length > 0) {
            badge.textContent = alerts.length;
            badge.style.display = 'inline-block';
        } else {
            badge.style.display = 'none';
        }
    } catch (e) {
        console.error('Stats load error:', e);
    }
}

async function loadDashboardPatients() {
    const tbody = document.getElementById('dashboard-patient-tbody');
    try {
        const patients = await apiFetch('/patients');
        patients.forEach(p => { _patientCache[p.id] = p; });
        if (!patients.length) {
            tbody.innerHTML = `<tr><td colspan="5">
        <div class="empty-state">
          <div class="empty-icon">👥</div>
          <h3>No patients yet</h3>
          <p>Seed demo data or add a patient to get started.</p>
        </div></td></tr>`;
            return;
        }

        const recent = patients.slice(0, 5);
        tbody.innerHTML = recent.map(p => `
      <tr class="patient-row" data-patient-id="${p.id}">
        <td>
          <div class="patient-name">${p.name}</div>
          <div class="patient-sub">${p.phone}</div>
        </td>
        <td>${p.surgery_type}</td>
        <td>${fmtDateOnly(p.surgery_date)}</td>
        <td>${riskBadge(p.latest_risk_level)}</td>
        <td><button class="btn btn-ghost btn-sm open-history-btn" data-patient-id="${p.id}">History →</button></td>
      </tr>
    `).join('');
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="5" style="color:var(--red);text-align:center;padding:20px">Error loading patients</td></tr>`;
        console.error(e);
    }
}

async function loadDashboardAlerts() {
    const el = document.getElementById('dashboard-alerts-body');
    try {
        const alerts = await apiFetch('/alerts');
        if (!alerts.length) {
            el.innerHTML = `<div class="empty-state">
        <div class="empty-icon">✅</div>
        <h3>No alerts</h3>
        <p>No red-level escalations have been triggered yet.</p>
      </div>`;
            return;
        }
        const recent = alerts.slice(0, 3);
        el.innerHTML = `<div style="display:flex;flex-direction:column;gap:12px">${recent.map(a => alertCard(a)).join('')}</div>`;
    } catch (e) {
        el.innerHTML = `<p style="color:var(--red)">Error loading alerts</p>`;
    }
}

/* ── Patients page ─────────────────────────────────── */

async function loadPatients() {
    const tbody = document.getElementById('patient-tbody');
    tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state"><div class="spinner"></div></div></td></tr>`;
    try {
        const patients = await apiFetch('/patients');
        patients.forEach(p => { _patientCache[p.id] = p; });
        if (!patients.length) {
            tbody.innerHTML = `<tr><td colspan="7">
        <div class="empty-state">
          <div class="empty-icon">👥</div>
          <h3>No patients registered</h3>
          <p>Click "Seed Demo Data" from the Dashboard or add a patient.</p>
        </div></td></tr>`;
            return;
        }
        tbody.innerHTML = patients.map(p => `
      <tr class="patient-row" data-patient-id="${p.id}">
        <td style="color:var(--text-3);font-size:12px">#${p.id}</td>
        <td>
          <div class="patient-name">${p.name}</div>
          <div class="patient-sub">${p.phone}</div>
        </td>
        <td>${p.surgery_type}</td>
        <td>${fmtDateOnly(p.surgery_date)}</td>
        <td>${riskBadge(p.latest_risk_level)}</td>
        <td>
          <div style="font-size:12px;color:var(--text-2)">${p.doctor_phone}</div>
        </td>
        <td>
          <button class="btn btn-ghost btn-sm open-history-btn" data-patient-id="${p.id}">View History</button>
        </td>
      </tr>
    `).join('');
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="7" style="color:var(--red);text-align:center;padding:20px">Failed to load patients: ${e.message}</td></tr>`;
    }
}

/* ── Alerts page ───────────────────────────────────── */

async function loadAlerts() {
    const el = document.getElementById('alerts-container');
    el.innerHTML = `<div class="empty-state"><div class="spinner"></div></div>`;
    try {
        const alerts = await apiFetch('/alerts');
        if (!alerts.length) {
            el.innerHTML = `<div class="empty-state">
        <div class="empty-icon">🎉</div>
        <h3>No alerts fired</h3>
        <p>No red-level escalations have been sent to doctors yet. This is good news!</p>
      </div>`;
            return;
        }
        el.innerHTML = `<div style="display:flex;flex-direction:column;gap:14px">${alerts.map(a => alertCard(a)).join('')}</div>`;
    } catch (e) {
        el.innerHTML = `<div class="empty-state"><p style="color:var(--red)">Error: ${e.message}</p></div>`;
    }
}

function alertCard(a) {
    return `
    <div class="alert-item">
      <div class="alert-header">
        <div>
          <div class="alert-name">🚨 ${a.patient_name}</div>
          <div style="font-size:12px;color:var(--text-2)">${a.patient_phone} → Doctor: ${a.doctor_phone}</div>
        </div>
        <div class="alert-time">${fmtDate(a.sent_at)}</div>
      </div>
      <div class="alert-summary">${a.symptom_summary}</div>
      <div class="alert-action">💊 ${a.recommended_action}</div>
    </div>
  `;
}

/* ── Scheduler page ────────────────────────────────── */

async function loadJobs() {
    const el = document.getElementById('jobs-body');
    const cnt = document.getElementById('job-count');
    el.innerHTML = `<div class="empty-state"><div class="spinner"></div></div>`;
    try {
        const data = await apiFetch('/scheduler/jobs');
        const jobs = data.jobs || [];
        cnt.textContent = `${jobs.length} job${jobs.length !== 1 ? 's' : ''}`;
        if (!jobs.length) {
            el.innerHTML = `<div class="empty-state">
        <div class="empty-icon">📭</div>
        <h3>No scheduled jobs</h3>
        <p>Add or seed patients to schedule check-in jobs.</p>
      </div>`;
            return;
        }
        el.innerHTML = jobs.map(j => `
      <div class="job-item">
        <div class="job-dot"></div>
        <div>
          <div class="job-id">${j.id}</div>
          <div class="job-name">${j.name}</div>
        </div>
        <div class="job-run">⏰ ${j.next_run_time && j.next_run_time !== 'None' ? j.next_run_time : 'Pending / Completed'}</div>
      </div>
    `).join('');
    } catch (e) {
        el.innerHTML = `<div class="empty-state"><p style="color:var(--red)">Error: ${e.message}</p></div>`;
        cnt.textContent = 'Error';
    }
}

/* ── Add Patient page ──────────────────────────────── */

async function addPatient(event) {
    event.preventDefault();
    const btn = document.getElementById('add-patient-btn');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Registering…';

    const payload = {
        name: document.getElementById('ap-name').value.trim(),
        phone: document.getElementById('ap-phone').value.trim(),
        surgery_type: document.getElementById('ap-surgery-type').value.trim(),
        surgery_date: document.getElementById('ap-surgery-date').value,
        doctor_phone: document.getElementById('ap-doctor-phone').value.trim(),
    };

    const resultEl = document.getElementById('add-result');
    const resultJson = document.getElementById('add-result-json');

    try {
        const data = await apiFetch('/patients', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        toast(`✅ Patient ${data.name} registered! Check-ins scheduled.`, 'success');
        resultEl.style.display = 'block';
        resultJson.textContent = JSON.stringify(data, null, 2);
        document.getElementById('add-patient-form').reset();
    } catch (e) {
        const msg = e.data?.detail || e.message;
        toast(`❌ Error: ${msg}`, 'error');
        resultEl.style.display = 'block';
        resultJson.textContent = JSON.stringify({ error: msg }, null, 2);
    } finally {
        btn.disabled = false;
        btn.innerHTML = '➕ Register Patient';
    }
}

function resetPatientForm() {
    document.getElementById('add-patient-form').reset();
    document.getElementById('add-result').style.display = 'none';
}

/* ── Seed demo data ────────────────────────────────── */

async function seedPatients() {
    const btn = document.getElementById('seed-btn');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Seeding…';
    try {
        const data = await apiFetch('/seed', { method: 'POST' });
        toast(`🌱 Seeded ${data.created.length} patient(s)${data.skipped.length ? ` (${data.skipped.length} skipped)` : ''}`, 'success', 5000);
        await loadDashboard();
    } catch (e) {
        toast(`❌ Seed failed: ${e.message}`, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = '🌱 Seed Demo Data';
    }
}

/* ── Simulate reply ────────────────────────────────── */

const SIM_EXAMPLES = {
    green: {
        phone: '+15550001001',
        body: "Feeling much better today! Pain is around a 2 out of 10. No fever, temperature is 98.6. I can walk around fine. The incision looks clean.",
    },
    yellow: {
        phone: '+15550002002',
        body: "Pain is about a 5 today, a bit more than yesterday. I have a low-grade temp, maybe 99.5. I can walk but it hurts a little around the knee.",
    },
    red: {
        phone: '+15550003003',
        body: "I'm in severe pain, around 9 out of 10. I have a fever of 102F and chills. The incision area looks red and swollen and there's some discharge. I can barely get up.",
    },
};

function fillSimExample(level) {
    const ex = SIM_EXAMPLES[level];
    document.getElementById('sim-phone').value = ex.phone;
    document.getElementById('sim-body').value = ex.body;
}

async function simulateReply() {
    const phone = document.getElementById('sim-phone').value.trim();
    const body = document.getElementById('sim-body').value.trim();
    if (!phone || !body) { toast('Please fill in phone and message', 'warning'); return; }

    const btn = document.getElementById('sim-btn');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Analyzing…';

    const resultEl = document.getElementById('sim-result');
    const resultJson = document.getElementById('sim-result-json');

    try {
        // Use URLSearchParams (application/x-www-form-urlencoded) — FastAPI
        // parses this reliably via python-multipart for Form() fields.
        const params = new URLSearchParams();
        params.append('From', `whatsapp:${phone}`);
        params.append('Body', body);
        params.append('MessageSid', `SM_sim_${Date.now()}`);

        const res = await fetch(API + '/webhook/whatsapp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: params.toString(),
        });
        const data = await res.json().catch(() => ({}));

        const risk = data.risk_level;
        const riskEmoji = { green: '🟢', yellow: '🟡', red: '🔴' }[risk] || '⚪';
        const type = risk === 'red' ? 'error' : risk === 'yellow' ? 'warning' : 'success';
        toast(`${riskEmoji} Analysis complete — Risk: ${(risk || '?').toUpperCase()}`, type, 5000);

        resultEl.style.display = 'block';
        resultJson.textContent = JSON.stringify(data, null, 2);

        // Refresh stats
        await loadDashboardStats();
    } catch (e) {
        toast(`❌ Simulation failed: ${e.message}`, 'error');
        resultEl.style.display = 'block';
        resultJson.textContent = JSON.stringify({ error: e.message }, null, 2);
    } finally {
        btn.disabled = false;
        btn.innerHTML = '▶️ Send Simulation';
    }
}

/* ── Patient History Modal ─────────────────────────── */

async function openHistory(patientId) {
    const modal = document.getElementById('history-modal');
    // Look up name/surgery from cache if available
    const cached = _patientCache[patientId];
    document.getElementById('modal-patient-name').textContent = cached ? cached.name : `Patient #${patientId}`;
    document.getElementById('modal-patient-sub').textContent = cached ? cached.surgery_type : '';
    document.getElementById('modal-body').innerHTML = `<div class="empty-state"><div class="spinner"></div></div>`;
    modal.classList.add('show');

    try {
        const data = await apiFetch(`/patients/${patientId}/history`);
        // Update cache
        if (data.patient) _patientCache[patientId] = data.patient;
        renderHistory(data);
    } catch (e) {
        document.getElementById('modal-body').innerHTML = `<p style="color:var(--red)">Error loading history: ${e.message}</p>`;
    }
}

function renderHistory(data) {
    const { patient, check_ins, alerts } = data;
    let html = '';

    // Patient info row
    html += `
    <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:24px">
      <div style="flex:1;min-width:160px">
        <div style="font-size:11px;color:var(--text-3);text-transform:uppercase;letter-spacing:1px;margin-bottom:4px">Phone</div>
        <div style="font-size:13px;font-weight:600;color:var(--text-0)">${patient.phone}</div>
      </div>
      <div style="flex:1;min-width:160px">
        <div style="font-size:11px;color:var(--text-3);text-transform:uppercase;letter-spacing:1px;margin-bottom:4px">Surgery Date</div>
        <div style="font-size:13px;font-weight:600;color:var(--text-0)">${fmtDateOnly(patient.surgery_date)}</div>
      </div>
      <div style="flex:1;min-width:160px">
        <div style="font-size:11px;color:var(--text-3);text-transform:uppercase;letter-spacing:1px;margin-bottom:4px">Current Risk</div>
        <div>${riskBadge(patient.latest_risk_level)}</div>
      </div>
      <div style="flex:1;min-width:160px">
        <div style="font-size:11px;color:var(--text-3);text-transform:uppercase;letter-spacing:1px;margin-bottom:4px">Doctor Phone</div>
        <div style="font-size:13px;color:var(--text-2)">${patient.doctor_phone}</div>
      </div>
    </div>
  `;

    // Check-ins timeline
    html += `<div class="section-divider"><span>Check-in Timeline</span></div><br>`;

    if (!check_ins.length) {
        html += `<div class="empty-state" style="padding:24px">
      <div class="empty-icon" style="font-size:32px">📋</div>
      <p>No check-ins sent yet</p>
    </div>`;
    } else {
        html += `<div class="timeline">`;
        check_ins.forEach(c => {
            const risk = c.risk_level;
            const dotClass = timelineDotClass(risk);
            const dotEmoji = timelineDotEmoji(risk);
            html += `
        <div class="timeline-item">
          <div class="timeline-dot ${dotClass}">${dotEmoji}</div>
          <div class="timeline-content">
            <div class="timeline-meta">
              <span class="timeline-title">Day ${c.day} Check-in</span>
              ${riskBadge(risk)}
              <span class="timeline-time">${c.sent_at ? fmtDate(c.sent_at) : 'Pending'}</span>
            </div>
            ${c.symptom_summary ? `<div class="timeline-text"><strong>Symptoms:</strong> ${c.symptom_summary}</div>` : ''}
            ${c.recommended_action ? `<div class="timeline-text" style="margin-top:4px"><strong>Action:</strong> ${c.recommended_action}</div>` : ''}
            ${c.patient_reply ? `<div class="timeline-reply">💬 "${c.patient_reply}"</div>` : ''}
          </div>
        </div>
      `;
        });
        html += `</div>`;
    }

    // Alerts
    if (alerts.length) {
        html += `<br><div class="section-divider"><span>Doctor Alerts (${alerts.length})</span></div><br>`;
        html += `<div style="display:flex;flex-direction:column;gap:10px">`;
        alerts.forEach(a => {
            html += alertCard(a);
        });
        html += `</div>`;
    }

    document.getElementById('modal-body').innerHTML = html;
}

function closeHistoryModal() {
    document.getElementById('history-modal').classList.remove('show');
}

function closeModal(event) {
    if (event.target.id === 'history-modal') closeHistoryModal();
}

/* ── Refresh all ───────────────────────────────────── */

async function refreshAll() {
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = '⏳ Refreshing…';
    await loadDashboard();
    btn.disabled = false;
    btn.textContent = '🔄 Refresh';
    toast('Dashboard refreshed', 'success', 2000);
}

/* ── Init ──────────────────────────────────────────── */

document.addEventListener('DOMContentLoaded', () => {
    // Set today's date as default for surgery date
    const today = new Date().toISOString().split('T')[0];
    const dateInput = document.getElementById('ap-surgery-date');
    if (dateInput) dateInput.value = today;

    // Delegated click handler for patient rows and history buttons
    document.addEventListener('click', (e) => {
        // History button click
        const histBtn = e.target.closest('.open-history-btn');
        if (histBtn) {
            e.stopPropagation();
            openHistory(parseInt(histBtn.dataset.patientId));
            return;
        }
        // Row click — but skip if clicking a button
        const row = e.target.closest('.patient-row');
        if (row && !e.target.closest('button')) {
            openHistory(parseInt(row.dataset.patientId));
        }
    });

    checkHealth();
    loadDashboard();

    // Periodic health check
    setInterval(checkHealth, 30000);
});
