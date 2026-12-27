// Bootstrap + navigation. Each tab's code lives in its own module.
import { api } from './api.js';
import { canEdit, isAdmin, loadMeta, loadSchedule, loadTechs, on, state } from './state.js';
import { renderFilters } from './filters.js';
import { attachGridEvents, currentWeekIndex, jumpToWeek, renderGrid, renderList, setMode, weekIndexOf } from './grid.js';
import { todayISO } from './util.js';
import { renderCerts } from './certs.js';
import { renderEquipment } from './equipment.js';
import { renderData, renderUsers } from './users.js';
import { openAssignmentModal, openModal, toast } from './modals.js';
import { openPrintPreview } from './print.js';
import { esc, formToObject, h } from './util.js';

const VIEWS = {
  schedule: () => renderGrid(),
  certs: () => renderCerts(),
  equipment: () => renderEquipment(),
  users: () => renderUsers(),
  data: () => renderData(),
};
let current = 'schedule';

function show(view) {
  if (!VIEWS[view] || ((view === 'users' || view === 'data') && !isAdmin())) view = 'schedule';
  current = view;
  document.querySelectorAll('.tab').forEach((t) => t.classList.toggle('active', t.dataset.view === view));
  document.querySelectorAll('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${view}`));
  if (location.hash !== `#${view}`) history.replaceState(null, '', `#${view}`);
  Promise.resolve(VIEWS[view]()).catch((e) => toast(e.message, true));
}

function changePassword() {
  const body = h(`<form class="form-grid">
    <label class="field full">Current password<input type="password" name="current_password" required autocomplete="current-password"></label>
    <label class="field full">New password (min 10 characters)<input type="password" name="new_password" minlength="10" required autocomplete="new-password"></label></form>`);
  openModal({ title: 'Change password', body, actions: [{ label: 'Cancel' }, { label: 'Update', cls: 'primary', onClick: async () => {
    if (!body.reportValidity()) return false;
    await api.post('/api/auth/change-password', formToObject(body)); toast('Password updated.');
  } }] });
}

async function init() {
  const meta = await loadMeta();
  document.getElementById('user-name').textContent = meta.user.display_name || meta.user.username;
  const rb = document.getElementById('user-role');
  rb.textContent = meta.user.role; rb.classList.add(meta.user.role);
  document.querySelectorAll('[data-admin]').forEach((el) => { el.hidden = !isAdmin(); });
  document.querySelectorAll('[data-editor]').forEach((el) => { el.hidden = !canEdit(); });

  await Promise.all([loadTechs(), loadSchedule()]);
  state.listWeek = currentWeekIndex();
  state.dailyWeek = currentWeekIndex();

  // month jump
  const sel = document.getElementById('jump-month');
  const seen = new Set();
  sel.innerHTML = '<option value="">Jump to month…</option>' + meta.weeks.filter((w) => !seen.has(w.month) && seen.add(w.month))
    .map((w) => `<option value="${w.index}">${esc(w.month_label)}</option>`).join('');
  const goWeek = (i) => {
    state.listWeek = i;
    if (state.mode === 'list') renderList();
    else if (state.mode === 'daily') { state.dailyWeek = i; state.dailyDay = null; renderGrid(); }
    else jumpToWeek(i);
  };
  sel.onchange = () => { if (sel.value !== '') goWeek(Number(sel.value)); sel.value = ''; };
  document.getElementById('btn-today').onclick = () => {
    const i = currentWeekIndex();
    if (state.mode === 'daily') {
      state.dailyWeek = i;
      const wk = meta.weeks[i];
      if (state.dailyDay) state.dailyDay = wk.days.includes(todayISO()) ? todayISO() : wk.days[0];
      renderGrid();
      return;
    }
    goWeek(i);
  };
  document.querySelectorAll('#view-mode button').forEach((b) => { b.onclick = () => setMode(b.dataset.mode); });
  document.getElementById('btn-add').onclick = () => openAssignmentModal(null, {});
  document.getElementById('btn-print').onclick = openPrintPreview;
  const menu = document.getElementById('export-menu');
  document.getElementById('btn-export').onclick = (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; };
  document.addEventListener('click', () => { menu.hidden = true; });
  document.getElementById('btn-filters').onclick = () => document.getElementById('filters').classList.toggle('open');
  document.getElementById('btn-logout').onclick = async () => { await api.post('/api/auth/logout'); location.href = '/login'; };
  document.getElementById('btn-password').onclick = changePassword;
  document.querySelectorAll('.tab').forEach((t) => { t.onclick = () => show(t.dataset.view); });

  on('filters', () => renderGrid());
  on('schedule', () => { renderFilters(); if (current === 'schedule') renderGrid(); });
  on('techs', () => { if (current === 'schedule') renderGrid(); if (current === 'certs') renderCerts(); });

  renderFilters();
  attachGridEvents();
  if (window.matchMedia('(max-width: 700px)').matches) setMode('list');
  show((location.hash || '#schedule').slice(1));
  if (current === 'schedule' && state.mode === 'grid') setTimeout(() => jumpToWeek(currentWeekIndex()), 50);
}

init().catch((e) => { if (e.status !== 401) toast(`Failed to load: ${e.message}`, true, 8000); });
