// Certification & qualification tracking per technician (+ ANDE-notes flags and profile).
import { api } from './api.js';
import { canEdit, isAdmin, loadTechs, state } from './state.js';
import { confirmDialog, openModal, toast } from './modals.js';
import { esc, fmtDate, formToObject, h, options, techById, techName } from './util.js';

let selected = null;
let teamFilter = 'all';

const STATUS_LABEL = { valid: 'Valid', expiring: 'Expiring < 60 days', expired: 'Expired', 'no-date': 'No expiration on file' };
const badge = (s) => `<span class="badge ${s}">${STATUS_LABEL[s] || s}</span>`;

function counts(t) {
  const c = { expired: 0, expiring: 0 };
  for (const x of t.certifications) if (c[x.status] !== undefined) c[x.status]++;
  return c;
}

export function renderCerts() {
  const el = document.getElementById('view-certs');
  if (!selected || !techById(selected)) selected = state.techs[0]?.id ?? null;
  const list = state.techs.map((t) => {
    const c = counts(t);
    return `<button data-tech="${t.id}" class="${t.id === selected ? 'active' : ''}"><span class="nm">${esc(techName(t))}</span>
      ${c.expired ? `<span class="badge expired">${c.expired}</span>` : ''}${c.expiring ? `<span class="badge expiring">${c.expiring}</span>` : ''}
      ${t.job_class_display ? `<span class="muted small">${esc(t.job_class_display)}</span>` : ''}</button>`;
  }).join('');
  el.innerHTML = `<div class="split">
      <div class="card"><div class="row"><h3 style="margin:0">Technicians</h3><span class="spacer"></span>
        ${canEdit() ? '<button class="btn small" data-add-tech>+ Tech</button>' : ''}</div>
        <div class="tech-list section-gap">${list}</div></div>
      <div><div id="tech-detail"></div><div class="card section-gap" id="team-certs"></div></div>
    </div>`;
  el.querySelectorAll('.tech-list button').forEach((b) => { b.onclick = () => { selected = Number(b.dataset.tech); renderCerts(); }; });
  el.querySelector('[data-add-tech]')?.addEventListener('click', () => openTechModal(null));
  renderDetail();
  renderTeam();
}

function renderDetail() {
  const box = document.getElementById('tech-detail');
  const t = techById(selected);
  if (!t) { box.innerHTML = '<div class="card empty-state">No technicians.</div>'; return; }
  const ed = canEdit();
  const rows = t.certifications.map((c) => `<tr>
      <td><b>${esc(c.cert_type)}</b>${c.level ? ` <span class="muted">${esc(c.level)}</span>` : ''}</td>
      <td>${esc(c.cert_number || '—')}<div class="muted small">${esc(c.issuer || '')}</div></td>
      <td>${esc(c.issue_date ? fmtDate(c.issue_date) : '—')}</td>
      <td>${esc(c.expiration_date ? fmtDate(c.expiration_date) : '—')}<div>${badge(c.status)}</div></td>
      <td>${esc(c.training_status || '—')}</td>
      <td class="small">${esc(c.notes || '')}</td>
      <td>${ed ? `<button class="btn small" data-edit="${c.id}">Edit</button> <button class="btn small danger" data-del="${c.id}">✕</button>` : ''}</td></tr>`).join('');
  box.innerHTML = `<div class="card">
    <div class="row"><h3 style="margin:0;font-size:18px">${esc(techName(t))}</h3>
      ${t.job_class_display ? `<span class="tag navy">Job class ${esc(t.job_class_display)}</span>` : ''}${t.dual_class ? '<span class="tag red">Dual class</span>' : ''}
      ${t.offshore ? '<span class="tag">Offshore</span>' : ''}${t.ropes ? '<span class="tag">Ropes</span>' : ''}
      <span class="spacer"></span>${ed ? '<button class="btn small" data-edit-tech>Edit profile</button>' : ''}
      ${isAdmin() ? '<button class="btn small danger" data-deact>Deactivate</button>' : ''}</div>
    <div class="section-gap">${(t.methods || []).map((m) => `<span class="tag">${esc(m)}</span>`).join('')}</div>
    ${t.notes ? `<p class="small muted">${esc(t.notes)}</p>` : ''}
    <div class="row section-gap">
      <label class="check"><input type="checkbox" data-flag="equipment_comm_sent" ${t.equipment_comm_sent ? 'checked' : ''} ${ed ? '' : 'disabled'}>Equipment communication sent</label>
      <label class="check"><input type="checkbox" data-flag="equipment_list_confirmed" ${t.equipment_list_confirmed ? 'checked' : ''} ${ed ? '' : 'disabled'}>Equipment list confirmed</label>
    </div>
    <label class="field section-gap">ANDE notes
      <textarea data-ande-notes ${ed ? '' : 'readonly'} placeholder="Notes from the ANDE NOTES tab…">${esc(t.ande_notes || '')}</textarea></label>
    ${ed ? '<div class="row" style="margin-top:6px"><button class="btn small" data-save-notes>Save notes</button></div>' : ''}
    <div class="row section-gap"><h3 style="margin:0">Certifications &amp; qualifications</h3><span class="spacer"></span>
      ${ed ? '<button class="btn primary small" data-add-cert>+ Certification</button>' : ''}</div>
    <div class="table-scroll section-gap"><table class="data"><thead><tr><th>Type</th><th>Cert # / issuer</th><th>Issued</th>
      <th>Expires</th><th>Training status</th><th>Notes</th><th></th></tr></thead>
      <tbody>${rows || '<tr><td colspan="7" class="muted">No certifications recorded.</td></tr>'}</tbody></table></div>
    <h3 class="section-gap">Equipment held</h3>
    <div>${t.equipment.length ? t.equipment.map((e) => `<span class="tag">${esc(e.asset_id)} · ${esc(e.name)}</span>`).join('') : '<span class="muted small">None assigned.</span>'}</div>
  </div>`;
  box.querySelectorAll('[data-flag]').forEach((cb) => {
    cb.onchange = async () => {
      try { await api.patch(`/api/certifications/technician/${t.id}/flags`, { [cb.dataset.flag]: cb.checked }); await loadTechs(); toast('Saved.'); }
      catch (e) { toast(e.message, true); cb.checked = !cb.checked; }
    };
  });
  box.querySelector('[data-save-notes]')?.addEventListener('click', async () => {
    await api.patch(`/api/certifications/technician/${t.id}/flags`, { ande_notes: box.querySelector('[data-ande-notes]').value });
    await loadTechs(); toast('Notes saved.');
  });
  box.querySelector('[data-add-cert]')?.addEventListener('click', () => openCertModal(null, t.id));
  box.querySelector('[data-edit-tech]')?.addEventListener('click', () => openTechModal(t));
  box.querySelector('[data-deact]')?.addEventListener('click', async () => {
    if (!(await confirmDialog(`Deactivate ${techName(t)}? They will be hidden from the schedule (history is kept) and their equipment returned.`, { okLabel: 'Deactivate' }))) return;
    await api.del(`/api/technicians/${t.id}`); selected = null; await loadTechs(); toast('Technician deactivated.');
  });
  box.querySelectorAll('[data-edit]').forEach((b) => { b.onclick = () => openCertModal(t.certifications.find((c) => c.id === Number(b.dataset.edit)), t.id); });
  box.querySelectorAll('[data-del]').forEach((b) => {
    b.onclick = async () => {
      const c = t.certifications.find((x) => x.id === Number(b.dataset.del));
      if (!(await confirmDialog(`Delete ${c.cert_type} for ${techName(t)}?`))) return;
      await api.del(`/api/certifications/${c.id}`); await loadTechs(); toast('Certification deleted.');
    };
  });
}

function renderTeam() {
  const el = document.getElementById('team-certs');
  const all = state.techs.flatMap((t) => t.certifications.map((c) => ({ ...c, tech: techName(t) })));
  const rows = all.filter((c) => teamFilter === 'all' || c.status === teamFilter)
    .sort((a, b) => (a.expiration_date || '9999').localeCompare(b.expiration_date || '9999'));
  const n = (s) => all.filter((c) => c.status === s).length;
  el.innerHTML = `<div class="row"><h3 style="margin:0">Team expiration overview</h3><span class="spacer"></span>
    <select data-team>${options([['all', `All (${all.length})`], ['expired', `Expired (${n('expired')})`], ['expiring', `Expiring < 60 days (${n('expiring')})`],
      ['valid', `Valid (${n('valid')})`], ['no-date', `No date on file (${n('no-date')})`]], teamFilter)}</select></div>
    <div class="table-scroll section-gap" style="max-height:340px;overflow:auto"><table class="data"><thead><tr><th>Technician</th><th>Type</th><th>Expires</th><th>Status</th><th>Training</th></tr></thead>
    <tbody>${rows.map((c) => `<tr><td>${esc(c.tech)}</td><td>${esc(c.cert_type)}</td><td>${esc(c.expiration_date ? fmtDate(c.expiration_date) : '—')}</td>
      <td>${badge(c.status)}</td><td>${esc(c.training_status || '')}</td></tr>`).join('') || '<tr><td colspan="5" class="muted">Nothing here.</td></tr>'}</tbody></table></div>`;
  el.querySelector('[data-team]').onchange = (e) => { teamFilter = e.target.value; renderTeam(); };
}

function openCertModal(c, techId) {
  const m = state.meta;
  const v = c || { cert_type: '', level: '', cert_number: '', issuer: '', issue_date: '', expiration_date: '', training_status: 'Current', notes: '' };
  const body = h(`<form class="form-grid">
      <label class="field">Type<input type="text" name="cert_type" list="cert-types" value="${esc(v.cert_type)}" required>
        <datalist id="cert-types">${m.cert_types.map((x) => `<option value="${esc(x)}">`).join('')}</datalist></label>
      <label class="field">Level<input type="text" name="level" value="${esc(v.level)}" placeholder="I / II / III"></label>
      <label class="field">Certificate #<input type="text" name="cert_number" value="${esc(v.cert_number)}"></label>
      <label class="field">Issuer<input type="text" name="issuer" value="${esc(v.issuer)}" placeholder="Acuren, EPRI/PDI, AWS, PCN…"></label>
      <label class="field">Issue date<input type="date" name="issue_date" value="${esc(v.issue_date || '')}"></label>
      <label class="field">Expiration date<input type="date" name="expiration_date" value="${esc(v.expiration_date || '')}"></label>
      <label class="field full">Training status<select name="training_status">${options(m.training_statuses, v.training_status, { blank: '—' })}</select></label>
      <label class="field full">Notes<textarea name="notes">${esc(v.notes)}</textarea></label></form>`);
  openModal({
    title: c ? `Edit ${c.cert_type}` : `Add certification – ${techName(techById(techId))}`, body,
    actions: [{ label: 'Cancel' }, {
      label: 'Save', cls: 'primary', onClick: async () => {
        if (!body.reportValidity()) return false;
        const payload = { ...formToObject(body), technician_id: techId };
        if (c) await api.put(`/api/certifications/${c.id}`, payload); else await api.post('/api/certifications', payload);
        await loadTechs(); toast('Certification saved.');
      },
    }],
  });
}

function openTechModal(t) {
  const m = state.meta;
  const v = t || { name: '', job_class: '435', secondary_job_class: '', methods: [], offshore: false, ropes: false, notes: '', sort_order: null };
  const body = h(`<form class="form-grid">
      <label class="field full">Name<input type="text" name="name" value="${esc(v.name)}" required></label>
      <label class="field">Job class<input type="text" name="job_class" value="${esc(v.job_class)}"></label>
      <label class="field">Second job class (dual)<input type="text" name="secondary_job_class" value="${esc(v.secondary_job_class)}" placeholder="e.g. 470"></label>
      <div class="field full">Methods<div class="row">${m.methods.map((x) => `<label class="check"><input type="checkbox" name="methods" data-multi="1" value="${esc(x)}" ${(v.methods || []).includes(x) ? 'checked' : ''}>${esc(x)}</label>`).join('')}</div></div>
      <label class="check"><input type="checkbox" name="offshore" ${v.offshore ? 'checked' : ''}>Offshore qualified</label>
      <label class="check"><input type="checkbox" name="ropes" ${v.ropes ? 'checked' : ''}>Rope access qualified</label>
      <label class="field">Sort order<input type="number" name="sort_order" value="${v.sort_order ?? ''}"></label>
      <label class="field full">Profile notes<textarea name="notes">${esc(v.notes)}</textarea></label></form>`);
  openModal({
    title: t ? `Edit ${techName(t)}` : 'Add technician', body,
    actions: [{ label: 'Cancel' }, {
      label: 'Save', cls: 'primary', onClick: async () => {
        if (!body.reportValidity()) return false;
        const f = formToObject(body);
        // Keep the saved order of methods (shown under the name on the schedule); newly checked ones go at the end.
        const checked = [].concat(f.methods || []);
        const prev = (v.methods || []).filter((x) => checked.includes(x));
        f.methods = [...prev, ...checked.filter((x) => !prev.includes(x))];
        const payload = { ...v, ...f, equipment_comm_sent: !!v.equipment_comm_sent, equipment_list_confirmed: !!v.equipment_list_confirmed,
          ande_notes: v.ande_notes || '', active: true };
        for (const k of ['id', 'certifications', 'cert_types', 'equipment', 'job_class_display', 'dual_class', 'created_at', 'updated_at']) delete payload[k];
        const res = t ? await api.put(`/api/technicians/${t.id}`, payload) : await api.post('/api/technicians', payload);
        selected = res.id; await loadTechs(); toast('Technician saved.');
      },
    }],
  });
}
