// Generic modal / toast helpers + the assignment add/edit/detail dialogs.
import { api } from './api.js';
import { canEdit, loadSchedule, state } from './state.js';
import { addDays, clientStyle, dow, esc, fmtDate, fmtRange, formToObject, h, options, parseISO, formatName, techById, techLabel, techName } from './util.js';

const root = () => document.getElementById('modal-root');

export function toast(msg, error = false, ms = 3200) {
  const el = h(`<div class="toast ${error ? 'error' : ''}" role="status">${esc(msg)}</div>`);
  document.body.appendChild(el);
  setTimeout(() => el.remove(), ms);
}

export function openModal({ title, body, actions = [], wide = false, onOpen }) {
  const back = h(`<div class="modal-backdrop"><div class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true">
      <header><h2>${esc(title)}</h2><button class="btn small ghost" data-close aria-label="Close">✕</button></header>
      <div class="body"></div><footer></footer></div></div>`);
  const bodyEl = back.querySelector('.body');
  if (typeof body === 'string') bodyEl.innerHTML = body; else if (body) bodyEl.appendChild(body);
  const footer = back.querySelector('footer');
  const close = () => { back.remove(); document.removeEventListener('keydown', onKey); };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
  back.querySelector('[data-close]').onclick = close;
  if (!actions.length) footer.remove();
  for (const a of actions) {
    const b = h(`<button class="btn ${a.cls || ''}">${esc(a.label)}</button>`);
    b.onclick = async () => {
      if (!a.onClick) return close();
      b.disabled = true;
      try { const keep = await a.onClick({ close, body: bodyEl, modal: back }); if (keep !== false) close(); }
      catch (e) { toast(e.message || String(e), true, 5000); }
      finally { b.disabled = false; }
    };
    footer.appendChild(b);
  }
  root().appendChild(back);
  onOpen?.(bodyEl, close);
  bodyEl.querySelector('input:not([type=hidden]),select,textarea')?.focus();
  return { close, body: bodyEl };
}

export function confirmDialog(message, { okLabel = 'Delete', danger = true, title = 'Please confirm' } = {}) {
  return new Promise((resolve) => {
    let done = false;
    const m = openModal({
      title, body: `<p>${esc(message)}</p>`,
      actions: [
        { label: 'Cancel', onClick: () => { done = true; resolve(false); } },
        { label: okLabel, cls: danger ? 'danger' : 'primary', onClick: () => { done = true; resolve(true); } },
      ],
    });
    const obs = new MutationObserver(() => { if (!document.body.contains(m.body)) { obs.disconnect(); if (!done) resolve(false); } });
    obs.observe(root(), { childList: true });
  });
}

/* ------------------------------------------------------------------ assignments */
function conflictHtml(list) {
  if (!list?.length) return '';
  return `<div class="warnbox"><strong>⚠ Double-booking:</strong> this technician is already booked on
    ${list.map((c) => `<div>• ${esc(c.client)}${c.location ? ' – ' + esc(c.location) : ''} (${esc(fmtRange(c.start_date, c.end_date))})</div>`).join('')}
    ${state.meta?.block_conflicts ? '' : '<div class="small">You can still save; it will be flagged on the schedule.</div>'}</div>`;
}

export function openAssignmentModal(existing = null, defaults = {}) {
  const a = existing || { technician_id: defaults.technician_id || '', client: '', location: '', start_date: defaults.start_date || '',
    end_date: defaults.end_date || '', shift: 'Days', crew_size: null, method: '', notes: '' };
  const m = state.meta;
  const selectedMethods = new Set(String(a.method || '').split('/').filter(Boolean));
  const techOpts = state.techs.map((t) => [t.id, techLabel(t)]);
  const body = h(`<form class="form-grid" autocomplete="off">
      <label class="field full">Technician<select name="technician_id" required>${options(techOpts, a.technician_id, { blank: 'Select technician…' })}</select></label>
      <label class="field">Client<input type="text" name="client" list="client-list" value="${esc(a.client)}" required placeholder="e.g. Shell">
        <datalist id="client-list">${m.clients.map((c) => `<option value="${esc(c.name)}">`).join('')}</datalist></label>
      <label class="field">Location / unit<input type="text" name="location" value="${esc(a.location)}" placeholder="Site, unit, shop"></label>
      <label class="field">Start date<input type="date" name="start_date" value="${esc(a.start_date)}" required></label>
      <label class="field">End date<input type="date" name="end_date" value="${esc(a.end_date)}" required></label>
      <div class="field full"><span class="small muted">Assign for one day (same start and end date) or a range of days:</span>
        <div class="row quick-range">
          <button type="button" class="btn small" data-quick="day">Single day</button>
          <button type="button" class="btn small" data-quick="weekdays">Mon–Fri of start week</button>
          <button type="button" class="btn small" data-quick="week">Whole week (Mon–Sun)</button>
        </div></div>
      <label class="field">Shift<select name="shift">${options(m.shifts, a.shift, { blank: '—' })}</select></label>
      <label class="field">Crew size<input type="number" name="crew_size" min="1" max="500" value="${a.crew_size ?? ''}"></label>
      <div class="field full">Method(s)<div class="row">${m.methods.map((x) => `<label class="check"><input type="checkbox" data-method value="${esc(x)}" ${selectedMethods.has(x) ? 'checked' : ''}>${esc(x)}</label>`).join('')}</div></div>
      <label class="field full">Notes<textarea name="notes" placeholder="Scope, contacts, PPE, equipment, PO…">${esc(a.notes)}</textarea></label>
      <div class="full" data-conflicts></div>
    </form>`);
  const box = body.querySelector('[data-conflicts]');
  const check = async () => {
    const f = formToObject(body);
    if (!f.technician_id || !f.start_date || !f.end_date || f.end_date < f.start_date) { box.innerHTML = ''; return; }
    try {
      const list = await api.post('/api/conflicts/check', { technician_id: Number(f.technician_id), start_date: f.start_date,
        end_date: f.end_date, exclude_id: existing?.id ?? null });
      box.innerHTML = conflictHtml(list);
    } catch { box.innerHTML = ''; }
  };
  const sundayOf = (iso) => addDays(iso, (7 - parseISO(iso).getDay()) % 7);
  body.querySelectorAll('[data-quick]').forEach((b) => {
    b.onclick = () => {
      const s = body.start_date.value;
      if (!s) { toast('Pick a start date first.', true); return; }
      if (b.dataset.quick === 'day') body.end_date.value = s;
      else if (b.dataset.quick === 'week') { const sun = sundayOf(s); body.start_date.value = addDays(sun, -6); body.end_date.value = sun; }
      else { const sun = sundayOf(s); body.start_date.value = addDays(sun, -6); body.end_date.value = addDays(sun, -2); }
      check();
    };
  });
  body.addEventListener('change', (e) => {
    if (e.target.name === 'start_date' && !body.end_date.value) body.end_date.value = e.target.value;
    if (['technician_id', 'start_date', 'end_date'].includes(e.target.name)) check();
  });
  const actions = [{ label: 'Cancel' }];
  if (existing) actions.unshift({ label: 'Delete', cls: 'danger', onClick: async ({ close }) => { if (await deleteAssignment(existing)) close(); return false; } });
  actions.push({
    label: existing ? 'Save changes' : 'Add assignment', cls: 'primary',
    onClick: async () => {
      if (!body.reportValidity()) return false;
      const f = formToObject(body);
      const payload = { ...f, technician_id: Number(f.technician_id),
        method: [...body.querySelectorAll('[data-method]:checked')].map((x) => x.value).join('/') };
      const res = existing ? await api.put(`/api/assignments/${existing.id}`, payload) : await api.post('/api/assignments', payload);
      await loadSchedule();
      if (res.conflicts?.length) toast(`Saved – ⚠ ${techName(techById(payload.technician_id))} is double-booked (${res.conflicts.length}).`, true, 5000);
      else toast(existing ? 'Assignment updated.' : 'Assignment added.');
    },
  });
  openModal({ title: existing ? 'Edit assignment' : (defaults.daily && a.start_date ? `New assignment – ${fmtDate(a.start_date)}` : 'New assignment'), body, actions });
  check();
}

export async function deleteAssignment(a) {
  if (!(await confirmDialog(`Delete ${a.client} for ${techName(techById(a.technician_id))} (${fmtRange(a.start_date, a.end_date)})?`))) return false;
  await api.del(`/api/assignments/${a.id}`);
  await loadSchedule();
  toast('Assignment deleted.');
  return true;
}

export function assignmentDetailHtml(a) {
  const t = techById(a.technician_id);
  const conflicts = state.conflicts.filter((c) => c.a_id === a.id || c.b_id === a.id);
  return `<dl class="detail">
    <dt>Technician</dt><dd>${esc(t ? techName(t) : formatName(a.technician_name))}${String(t?.job_class_display || '').trim() ? ` <span class="muted">(${esc(t.job_class_display)})</span>` : ''}</dd>
    <dt>Client</dt><dd>${esc(a.client)}</dd>
    <dt>Location</dt><dd>${esc(a.location || '—')}</dd>
    <dt>Dates</dt><dd>${esc(fmtDate(a.start_date))} → ${esc(fmtDate(a.end_date))}</dd>
    <dt>Shift</dt><dd>${esc(a.shift || '—')}</dd>
    <dt>Crew size</dt><dd>${a.crew_size ?? '—'}</dd>
    <dt>Method</dt><dd>${esc(a.method || '—')}</dd>
    <dt>Notes</dt><dd>${esc(a.notes || '—')}</dd>
    <dt>Updated</dt><dd class="small muted">${esc(a.updated_by || '')} · ${esc((a.updated_at || '').replace('T', ' ').slice(0, 16))} UTC · source: ${esc(a.source)}</dd>
  </dl>${conflicts.length ? `<div class="warnbox"><strong>⚠ Conflict:</strong> overlaps ${conflicts.map((c) => {
    const other = c.a_id === a.id ? c.b_client : c.a_client; return `${esc(other)} (${esc(fmtRange(c.overlap_start, c.overlap_end))})`; }).join(', ')}</div>` : ''}`;
}

export function openAssignmentDetail(a, ctx = {}) {
  const { bg, fg } = clientStyle(a.client);
  const actions = [{ label: 'Close' }];
  const day = ctx.day && a.start_date <= ctx.day && ctx.day <= a.end_date ? ctx.day : null;
  const multiDay = a.start_date !== a.end_date;
  let html = assignmentDetailHtml(a);
  if (canEdit()) {
    if (day && multiDay) {
      html += `<div class="infobox" style="margin-top:10px">This task runs ${esc(fmtRange(a.start_date, a.end_date))}.
        You can change or clear <b>${esc(fmtDate(day))}</b> only; the other days stay as they are.</div>`;
      actions.push({ label: `Clear ${dow(day)} only`, cls: 'danger', onClick: async ({ close }) => {
        if (!(await confirmDialog(`Clear ${a.client} for ${techName(techById(a.technician_id))} on ${fmtDate(day)} only? The other days of this assignment stay unchanged.`, { okLabel: 'Clear day' }))) return false;
        await api.post(`/api/assignments/${a.id}/day`, { day, action: 'clear' });
        await loadSchedule();
        toast(`Cleared ${fmtDate(day)}.`);
        close();
        return false;
      } });
      actions.push({ label: 'Delete all days', cls: 'danger', onClick: async ({ close }) => { if (await deleteAssignment(a)) close(); return false; } });
      actions.push({ label: 'Edit all days', onClick: () => { setTimeout(() => openAssignmentModal(a), 0); } });
      actions.push({ label: `Edit ${dow(day)} only`, cls: 'primary', onClick: () => { setTimeout(() => openDayEditModal(a, day), 0); } });
    } else {
      actions.unshift({ label: 'Delete', cls: 'danger', onClick: async ({ close }) => { if (await deleteAssignment(a)) close(); return false; } });
      actions.push({ label: 'Edit', cls: 'primary', onClick: () => { setTimeout(() => openAssignmentModal(a), 0); } });
    }
  }
  const m = openModal({ title: `${a.client}`, body: html, actions });
  m.body.closest('.modal').querySelector('header').style.cssText = `border-top: 6px solid ${bg}; border-radius: 10px 10px 0 0;`;
  void fg;
}

/** Edit ONE day of a multi-day assignment. The day is split out into its own assignment. */
export function openDayEditModal(a, day) {
  const m = state.meta;
  const selectedMethods = new Set(String(a.method || '').split('/').filter(Boolean));
  const techOpts = state.techs.map((t) => [t.id, techLabel(t)]);
  const body = h(`<form class="form-grid" autocomplete="off">
      <div class="infobox full">Changing <b>${esc(fmtDate(day))}</b> only. The rest of ${esc(a.client)} (${esc(fmtRange(a.start_date, a.end_date))}) stays unchanged.</div>
      <label class="field full">Technician<select name="technician_id" required>${options(techOpts, a.technician_id)}</select></label>
      <label class="field">Client<input type="text" name="client" list="client-list" value="${esc(a.client)}" required>
        <datalist id="client-list">${m.clients.map((c) => `<option value="${esc(c.name)}">`).join('')}</datalist></label>
      <label class="field">Location / unit<input type="text" name="location" value="${esc(a.location)}"></label>
      <label class="field">Shift<select name="shift">${options(m.shifts, a.shift, { blank: '—' })}</select></label>
      <label class="field">Crew size<input type="number" name="crew_size" min="1" max="500" value="${a.crew_size ?? ''}"></label>
      <div class="field full">Method(s)<div class="row">${m.methods.map((x) => `<label class="check"><input type="checkbox" data-method value="${esc(x)}" ${selectedMethods.has(x) ? 'checked' : ''}>${esc(x)}</label>`).join('')}</div></div>
      <label class="field full">Notes<textarea name="notes">${esc(a.notes)}</textarea></label>
      <div class="full" data-conflicts></div>
    </form>`);
  const box = body.querySelector('[data-conflicts]');
  const check = async () => {
    const f = formToObject(body);
    if (!f.technician_id) { box.innerHTML = ''; return; }
    try {
      const list = await api.post('/api/conflicts/check', { technician_id: Number(f.technician_id), start_date: day, end_date: day,
        exclude_id: Number(f.technician_id) === a.technician_id ? a.id : null });
      box.innerHTML = conflictHtml(list);
    } catch { box.innerHTML = ''; }
  };
  body.addEventListener('change', (e) => { if (e.target.name === 'technician_id') check(); });
  openModal({
    title: `Edit ${fmtDate(day)} only`, body,
    actions: [{ label: 'Cancel' }, {
      label: 'Save this day', cls: 'primary',
      onClick: async () => {
        if (!body.reportValidity()) return false;
        const f = formToObject(body);
        const assignment = { technician_id: Number(f.technician_id), client: f.client, location: f.location || '',
          start_date: day, end_date: day, shift: f.shift || '', crew_size: f.crew_size ?? null,
          method: [...body.querySelectorAll('[data-method]:checked')].map((x) => x.value).join('/'), notes: f.notes || '' };
        const res = await api.post(`/api/assignments/${a.id}/day`, { day, action: 'replace', assignment });
        await loadSchedule();
        if (res.conflicts?.length) toast(`Saved – ⚠ ${techName(techById(assignment.technician_id))} is double-booked (${res.conflicts.length}).`, true, 5000);
        else toast(`Updated ${fmtDate(day)} only.`);
      },
    }],
  });
  check();
}
