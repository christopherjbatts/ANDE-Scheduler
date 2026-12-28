// Filter sidebar for the schedule grid.
//  * Client filter        -> assignment level (non-matching chips are dimmed; techs without matches hidden if "hide empty")
//  * Method / cert / field-> technician level (qualification from roster methods + certification records)
import { emit, state } from './state.js';
import { clientStyle, esc, formatName } from './util.js';

const OFFSHORE_ROPES = [
  ['any', 'Any'], ['offshore', 'Offshore qualified'], ['ropes', 'Rope access qualified'],
  ['either', 'Offshore or ropes'], ['neither', 'Neither (onshore only)'],
];

export function clientNames() {
  const palette = state.meta.clients.map((c) => c.name);
  const extra = [...new Set(state.assignments.map((a) => a.client))].filter((c) => !palette.some((p) => p.toLowerCase() === c.toLowerCase()));
  return [...palette, ...extra.sort()];
}

export function filtersActive() {
  const f = state.filters;
  return f.clients.size || f.methods.size || f.certs.size || f.field !== 'any' || f.search || f.conflictsOnly;
}

export function assignmentMatches(a) {
  const f = state.filters;
  return !f.clients.size || f.clients.has(a.client);
}

function techQuals(t) {
  return new Set([...(t.methods || []), ...(t.cert_types || [])].map((x) => x.toUpperCase()));
}

export function techVisible(t) {
  const f = state.filters;
  if (f.search && !`${t.name} ${t.display_name || formatName(t.name)}`.toLowerCase().includes(f.search.toLowerCase())) return false;
  const q = techQuals(t);
  if (f.methods.size && ![...f.methods].some((m) => q.has(m.toUpperCase()) ||
      state.assignments.some((a) => a.technician_id === t.id && a.method.toUpperCase().split('/').includes(m.toUpperCase())))) return false;
  if (f.certs.size && ![...f.certs].some((c) => q.has(c.toUpperCase()))) return false;
  if (f.field === 'offshore' && !t.offshore) return false;
  if (f.field === 'ropes' && !t.ropes) return false;
  if (f.field === 'either' && !(t.offshore || t.ropes)) return false;
  if (f.field === 'neither' && (t.offshore || t.ropes)) return false;
  if (f.conflictsOnly && !state.conflicts.some((c) => c.technician_id === t.id)) return false;
  if (f.clients.size && f.hideEmpty && !state.assignments.some((a) => a.technician_id === t.id && assignmentMatches(a))) return false;
  return true;
}

function checks(group, list, selected, swatch = false) {
  return `<div class="filter-list">${list.map((v) => {
    const sw = swatch ? `<span class="swatch" style="background:${clientStyle(v).bg}"></span>` : '';
    return `<label class="check"><input type="checkbox" data-group="${group}" value="${esc(v)}" ${selected.has(v) ? 'checked' : ''}>${sw}${esc(v)}</label>`;
  }).join('')}</div>`;
}

export function renderFilters() {
  const el = document.getElementById('filters');
  const f = state.filters;
  el.innerHTML = `
    <div class="row"><strong style="color:var(--navy)">Filters</strong><span class="spacer"></span>
      <button class="btn small ghost" data-clear>Clear</button><button class="btn small only-mobile" data-close>✕</button></div>
    <h4>Technician</h4><input type="search" data-search placeholder="Search name…" value="${esc(f.search)}">
    <h4>Client</h4>${checks('clients', clientNames(), f.clients, true)}
    <label class="check small" style="margin-top:6px"><input type="checkbox" data-hide-empty ${f.hideEmpty ? 'checked' : ''}>Hide techs with no matching jobs</label>
    <h4>Method</h4>${checks('methods', state.meta.method_filters, f.methods)}
    <h4>Certification</h4>${checks('certs', state.meta.cert_filters, f.certs)}
    <h4>Offshore / ropes</h4><select data-field>${OFFSHORE_ROPES.map(([v, l]) => `<option value="${v}" ${f.field === v ? 'selected' : ''}>${l}</option>`).join('')}</select>
    <h4>Conflicts</h4><label class="check"><input type="checkbox" data-conflicts ${f.conflictsOnly ? 'checked' : ''}>Only double-booked techs</label>`;

  el.oninput = el.onchange = (e) => {
    const t = e.target;
    if (t.dataset.group) { const s = f[t.dataset.group]; t.checked ? s.add(t.value) : s.delete(t.value); }
    else if ('search' in t.dataset) f.search = t.value.trim();
    else if ('field' in t.dataset) f.field = t.value;
    else if ('conflicts' in t.dataset) f.conflictsOnly = t.checked;
    else if ('hideEmpty' in t.dataset) f.hideEmpty = t.checked;
    emit('filters');
  };
  el.querySelector('[data-clear]').onclick = resetFilters;
  el.querySelector('[data-close]').onclick = () => el.classList.remove('open');
}

export function resetFilters() {
  const f = state.filters;
  f.clients.clear(); f.methods.clear(); f.certs.clear(); f.field = 'any'; f.search = ''; f.conflictsOnly = false;
  renderFilters(); emit('filters');
}
