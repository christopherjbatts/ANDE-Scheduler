// Admin: user accounts, workbook import, backup/restore, audit log.
import { api } from './api.js';
import { loadSchedule, loadTechs, state } from './state.js';
import { confirmDialog, openModal, toast } from './modals.js';
import { esc, formatName, formToObject, h, options } from './util.js';

export async function renderUsers() {
  const el = document.getElementById('view-users');
  const users = await api.get('/api/users');
  el.innerHTML = `<div class="card"><div class="toolbar"><h3 style="margin:0">User accounts</h3><span class="spacer"></span>
      <button class="btn primary" data-add>+ User</button></div>
    <p class="small muted">Roles: <b>admin</b> – everything incl. users &amp; imports · <b>lead</b> – edit schedule, certs, equipment ·
      <b>viewer</b> – read-only (field techs). Disabling a user or resetting a password signs them out everywhere.</p>
    <div class="table-scroll"><table class="data"><thead><tr><th>Username</th><th>Display name</th><th>Role</th><th>Status</th><th>Updated</th><th></th></tr></thead>
    <tbody>${users.map((u) => `<tr><td><b>${esc(u.username)}</b>${u.id === state.meta.user.id ? ' <span class="muted small">(you)</span>' : ''}</td>
      <td>${esc(u.display_name)}</td><td><span class="role-badge ${esc(u.role)}">${esc(u.role)}</span></td>
      <td>${u.active ? '<span class="badge valid">Active</span>' : '<span class="badge expired">Disabled</span>'}</td>
      <td class="small muted">${esc((u.updated_at || '').slice(0, 10))}</td>
      <td><button class="btn small" data-edit="${u.id}">Edit</button></td></tr>`).join('')}</tbody></table></div></div>`;
  el.querySelector('[data-add]').onclick = () => userModal(null);
  el.querySelectorAll('[data-edit]').forEach((b) => { b.onclick = () => userModal(users.find((u) => u.id === Number(b.dataset.edit))); });
}

function userModal(u) {
  const body = h(`<form class="form-grid">
      <label class="field">Username<input type="text" name="username" value="${esc(u?.username || '')}" ${u ? 'disabled' : 'required'} pattern="[A-Za-z0-9_.@\\-]{3,60}"></label>
      <label class="field">Display name<input type="text" name="display_name" value="${esc(u?.display_name || '')}"></label>
      <label class="field">Role<select name="role">${options(state.meta.roles, u?.role || 'viewer')}</select></label>
      ${u ? `<label class="check" style="align-self:end"><input type="checkbox" name="active" ${u.active ? 'checked' : ''}>Active</label>` : ''}
      <label class="field full">${u ? 'Reset password (leave blank to keep)' : 'Password'}
        <input type="password" name="password" minlength="10" autocomplete="new-password" ${u ? '' : 'required'}></label>
      <p class="full small muted">Minimum 10 characters. Share new passwords with the user directly (not by group email).</p></form>`);
  openModal({
    title: u ? `Edit ${u.username}` : 'New user', body,
    actions: [{ label: 'Cancel' }, {
      label: 'Save', cls: 'primary', onClick: async () => {
        if (!body.reportValidity()) return false;
        const p = formToObject(body);
        if (u) { if (!p.password) delete p.password; await api.put(`/api/users/${u.id}`, p); }
        else await api.post('/api/users', p);
        await renderUsers(); toast('User saved.');
      },
    }],
  });
}

export async function renderData() {
  const el = document.getElementById('view-data');
  el.innerHTML = `<div class="card"><h3>Import the Rev.0 schedule workbook</h3>
      <p class="small">Upload <code>2026 Houston Area Operations - Schedule Worksheet - Rev.0.xlsm</code>. The importer reads the
      <b>ANDE NOTES</b> tab (notes, third-party certs, equipment communication / list confirmed) and the call-out grid
      (date header row + technician rows). Always <b>Preview</b> first. Re-importing replaces only previously imported rows; manual edits are kept.</p>
      <div class="row"><input type="file" accept=".xlsm,.xlsx" data-wb style="max-width:340px">
        <label class="check"><input type="checkbox" data-replace checked>Replace previous workbook import</label>
        <button class="btn" data-preview>Preview</button><button class="btn primary" data-import disabled>Import</button></div>
      <div data-result class="section-gap"></div></div>
    <div class="card section-gap"><h3>Backup &amp; restore</h3>
      <div class="row"><a class="btn" href="/api/export/backup.json">Download JSON backup</a>
        <a class="btn" href="/api/export/schedule.xlsx">Excel call-out schedule</a><a class="btn" href="/api/export/assignments.csv">Assignments CSV</a></div>
      <p class="small muted">Restore replaces all technicians, assignments, certifications and equipment with the backup file (user accounts are untouched).</p>
      <div class="row"><input type="file" accept=".json" data-restore-file style="max-width:340px"><button class="btn danger" data-restore>Restore backup…</button></div></div>
    <div class="card section-gap"><h3>Recent activity</h3><div data-audit class="table-scroll" style="max-height:360px;overflow:auto"></div></div>`;

  const res = el.querySelector('[data-result]');
  const fileInp = el.querySelector('[data-wb]');
  const importBtn = el.querySelector('[data-import]');
  const run = async (dry) => {
    if (!fileInp.files[0]) { toast('Choose the workbook file first.', true); return; }
    const fd = new FormData(); fd.append('file', fileInp.files[0]);
    const replace = el.querySelector('[data-replace]').checked;
    res.innerHTML = '<span class="muted">Reading workbook…</span>';
    try {
      const r = await api.upload(`/api/admin/import-workbook?dry_run=${dry}&replace=${replace}`, fd);
      res.innerHTML = importSummary(r);
      importBtn.disabled = !dry || !r.assignments_found && !r.technicians_with_notes.length;
      if (!dry) { await Promise.all([loadTechs(), loadSchedule()]); toast(`Imported ${r.assignments_imported} assignments.`); }
    } catch (e) { res.innerHTML = `<div class="warnbox">${esc(e.message)}</div>`; }
  };
  el.querySelector('[data-preview]').onclick = () => run(true);
  importBtn.onclick = async () => { if (await confirmDialog('Import this workbook into the live schedule?', { okLabel: 'Import', danger: false })) run(false); };
  el.querySelector('[data-restore]').onclick = async () => {
    const f = el.querySelector('[data-restore-file]').files[0];
    if (!f) { toast('Choose a backup .json file first.', true); return; }
    if (!(await confirmDialog('Replace ALL schedule data with this backup? Download a fresh backup first if unsure.', { okLabel: 'Restore' }))) return;
    const fd = new FormData(); fd.append('file', f);
    try { const r = await api.upload('/api/admin/restore', fd); await Promise.all([loadTechs(), loadSchedule()]); toast(`Restored: ${JSON.stringify(r.restored)}`); }
    catch (e) { toast(e.message, true, 6000); }
  };
  const log = await api.get('/api/users/audit/log?limit=150');
  el.querySelector('[data-audit]').innerHTML = `<table class="data"><thead><tr><th>When (UTC)</th><th>User</th><th>Action</th><th>What</th><th>Detail</th></tr></thead>
    <tbody>${log.map((x) => `<tr><td class="small">${esc(x.at.replace('T', ' ').slice(0, 16))}</td><td>${esc(x.username)}</td><td>${esc(x.action)}</td>
      <td>${esc(x.entity)}${x.entity_id ? ' #' + x.entity_id : ''}</td><td class="small">${esc(x.detail)}</td></tr>`).join('')}</tbody></table>`;
}

function importSummary(r) {
  const prev = (r.assignments_preview || []).slice(0, 60);
  return `<div class="infobox">${r.dry_run ? '<b>Preview only – nothing saved yet.</b>' : '<b>Import complete.</b>'}
      Sheets: ${esc(r.sheets.join(', '))} · Notes tab: ${esc(r.notes_sheet || 'not found')} ·
      Assignments found: <b>${r.assignments_found}</b> · Certs: ${r.certs_found} · Techs with notes: ${r.technicians_with_notes.length}
      ${r.dry_run ? '' : `<br>Imported ${r.assignments_imported}, replaced ${r.assignments_replaced}, certs ${r.certs_imported}, techs updated ${r.technicians_updated}.`}</div>
    ${r.warnings.length ? `<div class="warnbox">${r.warnings.map(esc).join('<br>')}</div>` : ''}
    ${r.unmatched_names.length ? `<p class="small muted">Names not on the 14-person roster (skipped): ${esc(r.unmatched_names.join(', '))}</p>` : ''}
    ${prev.length ? `<div class="table-scroll section-gap" style="max-height:300px;overflow:auto"><table class="data"><thead><tr><th>Tech</th><th>Client</th>
      <th>Location</th><th>Dates</th><th>Shift</th><th>Method</th></tr></thead><tbody>${prev.map((a) => `<tr><td>${esc(formatName(a.technician))}</td><td>${esc(a.client)}</td>
      <td>${esc(a.location)}</td><td>${esc(a.start_date)} → ${esc(a.end_date)}</td><td>${esc(a.shift)}</td><td>${esc(a.method)}</td></tr>`).join('')}</tbody></table></div>` : ''}`;
}
