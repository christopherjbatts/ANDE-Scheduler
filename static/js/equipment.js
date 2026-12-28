// Equipment inventory + assign / return to technicians.
import { api } from './api.js';
import { canEdit, loadTechs, state } from './state.js';
import { confirmDialog, openModal, toast } from './modals.js';
import { esc, fmtDate, formatName, formToObject, h, options, techName, todayISO } from './util.js';

let items = [];
const f = { q: '', category: '', status: '', technician_id: '' };

export async function loadEquipment() {
  const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
  items = await api.get(`/api/equipment?${p}`);
}

export async function renderEquipment() {
  const el = document.getElementById('view-equipment');
  await loadEquipment();
  const m = state.meta;
  const ed = canEdit();
  const techOpts = state.techs.map((t) => [t.id, techName(t)]);
  const rows = items.map((e) => `<tr>
      <td><b>${esc(e.asset_id)}</b></td><td>${esc(e.name)}</td><td>${esc(e.category)}</td><td>${esc(e.serial_number || '—')}</td>
      <td><span class="badge ${esc(e.status)}">${esc(e.status)}</span></td>
      <td>${esc(e.technician_name ? formatName(e.technician_name) : '—')}</td><td>${esc(e.checkout_date ? fmtDate(e.checkout_date) : '—')}</td>
      <td>${esc(e.calibration_due ? fmtDate(e.calibration_due) : '—')}${e.calibration_due && e.calibration_due < todayISO() ? ' <span class="badge expired">Due</span>' : ''}</td>
      <td class="small">${esc(e.notes || '')}</td>
      <td style="white-space:nowrap">${ed ? `${e.technician_id ? `<button class="btn small" data-return="${e.id}">Return</button>` : `<button class="btn small" data-assign="${e.id}">Assign</button>`}
        <button class="btn small" data-edit="${e.id}">Edit</button> <button class="btn small danger" data-del="${e.id}">✕</button>`
        : `<button class="btn small" data-edit="${e.id}">View</button>`}</td></tr>`).join('');

  const holders = state.techs.map((t) => ({ t, kits: t.equipment })).filter((x) => x.kits.length);
  el.innerHTML = `<div class="card">
      <div class="toolbar"><h3 style="margin:0">Equipment inventory</h3><span class="spacer"></span>
        <input type="search" data-f="q" placeholder="Search asset, name, serial, tech…" value="${esc(f.q)}" style="width:230px">
        <select data-f="category">${options(m.equipment_categories, f.category, { blank: 'All categories' })}</select>
        <select data-f="status">${options(m.equipment_statuses, f.status, { blank: 'All statuses' })}</select>
        <select data-f="technician_id">${options(techOpts, f.technician_id, { blank: 'Any technician' })}</select>
        ${ed ? '<button class="btn primary" data-add>+ Equipment</button>' : ''}</div>
      <div class="table-scroll"><table class="data"><thead><tr><th>Asset ID</th><th>Name</th><th>Category</th><th>Serial</th><th>Status</th>
        <th>Assigned to</th><th>Checked out</th><th>Cal. due</th><th>Notes</th><th></th></tr></thead>
        <tbody>${rows || `<tr><td colspan="10"><div class="empty-state">No equipment ${Object.values(f).some(Boolean) ? 'matches these filters' : 'recorded yet – add AUT/TOFD/Navi kits, OmniScan units, wedges and calibration blocks'}.</div></td></tr>`}</tbody></table></div>
    </div>
    <div class="card section-gap"><h3>Who has what</h3>
      ${holders.length ? `<div class="kit-cards">${holders.map(({ t, kits }) => `<div class="card"><h4>${esc(techName(t))}</h4>
        ${kits.map((k) => `<div class="small">• <b>${esc(k.asset_id)}</b> ${esc(k.name)} <span class="muted">(${esc(k.category)})</span></div>`).join('')}</div>`).join('')}</div>`
        : '<div class="muted">No equipment is currently assigned to a technician.</div>'}</div>`;

  let timer;
  el.querySelectorAll('[data-f]').forEach((inp) => {
    const go = () => { f[inp.dataset.f] = inp.value; renderEquipment(); };
    if (inp.type === 'search') inp.oninput = () => { clearTimeout(timer); timer = setTimeout(go, 300); };
    else inp.onchange = go;
  });
  el.querySelector('[data-add]')?.addEventListener('click', () => openEquipModal(null));
  const byId = (id) => items.find((x) => x.id === Number(id));
  el.querySelectorAll('[data-edit]').forEach((b) => { b.onclick = async () => openEquipModal(await api.get(`/api/equipment/${b.dataset.edit}`)); });
  el.querySelectorAll('[data-assign]').forEach((b) => { b.onclick = () => openAssign(byId(b.dataset.assign)); });
  el.querySelectorAll('[data-return]').forEach((b) => { b.onclick = () => openReturn(byId(b.dataset.return)); });
  el.querySelectorAll('[data-del]').forEach((b) => {
    b.onclick = async () => {
      const e = byId(b.dataset.del);
      if (!(await confirmDialog(`Delete ${e.asset_id} (${e.name}) from the inventory?`))) return;
      await api.del(`/api/equipment/${e.id}`); await refresh(); toast('Equipment deleted.');
    };
  });
}

async function refresh() { await loadTechs(); await renderEquipment(); }

function openEquipModal(e) {
  const m = state.meta;
  const v = e || { asset_id: '', name: '', category: 'AUT Kit', serial_number: '', status: 'Available', technician_id: '', checkout_date: '', calibration_due: '', notes: '' };
  const ed = canEdit();
  const dis = ed ? '' : 'disabled';
  const body = h(`<div><form class="form-grid">
      <label class="field">Asset ID<input type="text" name="asset_id" value="${esc(v.asset_id)}" required ${dis}></label>
      <label class="field">Category<select name="category" ${dis}>${options(m.equipment_categories, v.category)}</select></label>
      <label class="field full">Name / description<input type="text" name="name" value="${esc(v.name)}" required placeholder="e.g. OmniScan X3 64:128" ${dis}></label>
      <label class="field">Serial #<input type="text" name="serial_number" value="${esc(v.serial_number)}" ${dis}></label>
      <label class="field">Status<select name="status" ${dis}>${options(m.equipment_statuses, v.status)}</select></label>
      <label class="field">Assigned technician<select name="technician_id" ${dis}>${options(state.techs.map((t) => [t.id, techName(t)]), v.technician_id, { blank: '— none —' })}</select></label>
      <label class="field">Checkout date<input type="date" name="checkout_date" value="${esc(v.checkout_date || '')}" ${dis}></label>
      <label class="field">Calibration due<input type="date" name="calibration_due" value="${esc(v.calibration_due || '')}" ${dis}></label>
      <label class="field full">Notes<textarea name="notes" ${dis}>${esc(v.notes)}</textarea></label></form>
      ${e?.history?.length ? `<h4 style="margin:14px 0 6px;color:var(--navy)">History</h4><div class="small" style="max-height:160px;overflow:auto">
        ${e.history.map((x) => `<div>${esc(x.at.replace('T', ' ').slice(0, 16))} UTC · <b>${esc(x.action)}</b> ${esc(formatName(x.technician_name))} ${esc(x.detail)} <span class="muted">(${esc(x.username)})</span></div>`).join('')}</div>` : ''}</div>`);
  const form = body.querySelector('form');
  openModal({
    title: e ? `${e.asset_id} – ${e.name}` : 'Add equipment', body,
    actions: ed ? [{ label: 'Cancel' }, {
      label: 'Save', cls: 'primary', onClick: async () => {
        if (!form.reportValidity()) return false;
        const p = formToObject(form);
        p.technician_id = p.technician_id ? Number(p.technician_id) : null;
        if (e) await api.put(`/api/equipment/${e.id}`, p); else await api.post('/api/equipment', p);
        await refresh(); toast('Equipment saved.');
      },
    }] : [{ label: 'Close' }],
  });
}

function openAssign(e) {
  const body = h(`<form class="form-grid">
      <label class="field full">Technician<select name="technician_id" required>${options(state.techs.map((t) => [t.id, techName(t)]), '', { blank: 'Select…' })}</select></label>
      <label class="field">Checkout date<input type="date" name="checkout_date" value="${todayISO()}"></label>
      <label class="field full">Note<input type="text" name="note" placeholder="Job, shipping info…"></label></form>`);
  openModal({
    title: `Assign ${e.asset_id}`, body,
    actions: [{ label: 'Cancel' }, {
      label: 'Assign', cls: 'primary', onClick: async () => {
        if (!body.reportValidity()) return false;
        const p = formToObject(body);
        await api.post(`/api/equipment/${e.id}/assign`, { ...p, technician_id: Number(p.technician_id) });
        await refresh(); toast('Equipment assigned.');
      },
    }],
  });
}

function openReturn(e) {
  const body = h(`<form class="form-grid">
      <p class="full">Return <b>${esc(e.asset_id)}</b> from <b>${esc(formatName(e.technician_name))}</b>.</p>
      <label class="field">Status after return<select name="status">${options(['Available', 'Calibration', 'Repair'], 'Available')}</select></label>
      <label class="field full">Note / condition<input type="text" name="note"></label></form>`);
  openModal({
    title: `Return ${e.asset_id}`, body,
    actions: [{ label: 'Cancel' }, {
      label: 'Return', cls: 'primary', onClick: async () => {
        await api.post(`/api/equipment/${e.id}/unassign`, formToObject(body));
        await refresh(); toast('Equipment returned.');
      },
    }],
  });
}
