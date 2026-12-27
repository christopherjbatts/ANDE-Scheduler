// Schedule grid: rows = technicians, columns = Monday-Sunday week blocks with END OF WEEK markers.
import { canEdit, state } from './state.js';
import { assignmentMatches, resetFilters, techVisible } from './filters.js';
import { openAssignmentDetail, openAssignmentModal } from './modals.js';
import { handleDailyClick, renderDaily } from './daily.js';
import { clientStyle, daysBetween, dow, esc, fmtDate, fmtRange, shiftShort, techById, todayISO } from './util.js';

const wrap = () => document.getElementById('grid-wrap');

export function weekIndexOf(iso) {
  const w = state.meta.weeks;
  return Math.floor(daysBetween(w[0].start, iso) / 7);
}

export function currentWeekIndex() {
  const n = state.meta.weeks.length;
  return Math.min(Math.max(weekIndexOf(todayISO()), 0), n - 1);
}

/** Map techId -> weekIndex -> [assignments] */
function bucket() {
  const n = state.meta.weeks.length;
  const map = new Map();
  for (const a of state.assignments) {
    const s = Math.max(weekIndexOf(a.start_date), 0);
    const e = Math.min(weekIndexOf(a.end_date), n - 1);
    if (e < 0 || s > n - 1) continue;
    if (!map.has(a.technician_id)) map.set(a.technician_id, new Map());
    const tm = map.get(a.technician_id);
    for (let i = s; i <= e; i++) { if (!tm.has(i)) tm.set(i, []); tm.get(i).push(a); }
  }
  return map;
}

function chip(a, week) {
  const { bg, fg } = clientStyle(a.client);
  const conflict = state.conflictIds.has(a.id);
  const partial = a.start_date > week.start || a.end_date < week.end;
  const s = a.start_date > week.start ? a.start_date : week.start;
  const e = a.end_date < week.end ? a.end_date : week.end;
  const sub = [a.location, shiftShort(a.shift), partial ? `${dow(s)}–${dow(e)}` : ''].filter(Boolean).join(' · ');
  return `<div class="chip ${conflict ? 'conflict' : ''} ${assignmentMatches(a) ? '' : 'dim'}" data-id="${a.id}"
      style="background:${bg};color:${fg}">${conflict ? '⚠ ' : ''}<b>${esc(a.client)}</b>${sub ? `<span class="sub">${esc(sub)}</span>` : ''}</div>`;
}

export function renderGrid() {
  if (state.mode === 'daily') {
    renderDaily();
    renderLegend();
    renderConflictBanner();
    return;
  }
  const weeks = state.meta.weeks;
  const todayIdx = weekIndexOf(todayISO());
  const techs = state.techs.filter(techVisible);
  const b = bucket();
  const editable = canEdit();

  // month header row
  let months = '<tr class="months"><th class="tech-col">Houston Area Ops</th>';
  let i = 0;
  while (i < weeks.length) {
    let j = i; while (j < weeks.length && weeks[j].month === weeks[i].month) j++;
    months += `<th colspan="${(j - i) * 2}">${esc(weeks[i].month_label)}</th>`;
    i = j;
  }
  months += '</tr>';
  let head = '<tr class="weeks"><th class="tech-col">Technician</th>';
  for (const w of weeks) {
    head += `<th class="week ${w.index === todayIdx ? 'today' : ''}" data-week="${w.index}">Wk ${w.number}<br>${esc(w.label)}</th>` +
      `<th class="eow" title="END OF WEEK"><span>END OF WEEK</span></th>`;
  }
  head += '</tr>';

  let body = '';
  for (const t of techs) {
    const tm = b.get(t.id) || new Map();
    body += `<tr data-tech="${t.id}"><td class="tech-col"><div class="tech-name" data-tech-name="${t.id}">${esc(t.name)}</div>
      <div class="tech-meta">${esc(t.job_class_display)}${t.dual_class ? ' <span class="dual">DUAL</span>' : ''} · ${esc((t.methods || []).join('/'))}
      ${t.offshore ? ' · OFF' : ''}${t.ropes ? ' · ROPES' : ''}</div></td>`;
    for (const w of weeks) {
      const list = (tm.get(w.index) || []).slice().sort((x, y) => x.start_date.localeCompare(y.start_date));
      const conflict = list.some((a) => state.conflictIds.has(a.id)) && list.length > 1;
      body += `<td class="week ${editable ? 'editable' : ''} ${w.index === todayIdx ? 'today' : ''} ${conflict ? 'conflict' : ''}"
        data-week="${w.index}" data-tech="${t.id}">${list.map((a) => chip(a, w)).join('')}</td><td class="eow"></td>`;
    }
    body += '</tr>';
  }
  if (!techs.length) {
    body = `<tr><td class="tech-col" colspan="1"></td><td colspan="${weeks.length * 2}"><div class="empty-state">No technicians match the current filters.</div></td></tr>`;
  }
  const empty = !state.assignments.length
    ? `<div class="infobox" style="margin:8px">No assignments loaded yet. ${canEdit() ? 'Click any cell to add one, or' : 'An admin can'} import the Rev.0 workbook under <b>Import / Backup</b>.</div>` : '';
  wrap().innerHTML = `${empty}<table class="grid"><thead>${months}${head}</thead><tbody>${body}</tbody></table>`;
  renderLegend();
  renderConflictBanner();
  if (state.mode === 'list') renderList();
}

export function renderLegend() {
  const used = new Set(state.assignments.map((a) => a.client));
  document.getElementById('legend').innerHTML = state.meta.clients
    .map((c) => `<span style="${used.has(c.name) || !used.size ? '' : 'opacity:.55'}"><i class="swatch" style="background:${c.color}"></i>${esc(c.name)}</span>`)
    .join('') + `<span><i class="swatch" style="background:#fff;outline:2px solid var(--danger)"></i>Double-booked</span>`;
}

export function renderConflictBanner() {
  const el = document.getElementById('conflict-banner');
  const list = state.conflicts;
  if (!list.length) { el.innerHTML = ''; return; }
  el.innerHTML = `<div class="banner conflict"><strong>⚠ ${list.length} scheduling conflict${list.length > 1 ? 's' : ''}</strong>
    – technicians double-booked across overlapping dates. Click one to jump to it.
    <ul>${list.map((c, k) => `<li data-k="${k}"><b>${esc(c.technician_name)}</b>: ${esc(c.a_client)} ↔ ${esc(c.b_client)}
      (${esc(fmtRange(c.overlap_start, c.overlap_end))})</li>`).join('')}</ul></div>`;
  el.querySelectorAll('li').forEach((li) => {
    li.onclick = () => {
      const c = list[Number(li.dataset.k)];
      setMode('grid');
      const t = techById(c.technician_id);
      if (t && !techVisible(t)) resetFilters();
      if (state.mode === 'daily') {
        state.dailyWeek = Math.min(Math.max(weekIndexOf(c.overlap_start), 0), state.meta.weeks.length - 1);
        if (state.dailyDay) state.dailyDay = c.overlap_start;
        renderGrid();
        return;
      }
      requestAnimationFrame(() => jumpToWeek(weekIndexOf(c.overlap_start), c.technician_id));
    };
  });
}

export function jumpToWeek(idx, techId = null) {
  const w = wrap();
  const th = w.querySelector(`thead th.week[data-week="${idx}"]`);
  if (!th) return;
  const techCol = w.querySelector('thead .tech-col')?.offsetWidth || 190;
  const left = w.scrollLeft + th.getBoundingClientRect().left - w.getBoundingClientRect().left - techCol - 8;
  w.scrollTo({ left: Math.max(left, 0), behavior: 'smooth' });
  if (techId) {
    const cell = w.querySelector(`td.week[data-week="${idx}"][data-tech="${techId}"]`);
    if (cell) {
      cell.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      cell.classList.remove('flash'); void cell.offsetWidth; cell.classList.add('flash');
    }
  }
}

/* ---------------- tooltip + click handling (event delegation, attached once) */
const tip = () => document.getElementById('tooltip');
function tooltipHtml(a) {
  const conflict = state.conflictIds.has(a.id);
  return `<div class="tt-title">${esc(a.client)}${a.location ? ' – ' + esc(a.location) : ''}</div>
    ${esc(fmtDate(a.start_date))} → ${esc(fmtDate(a.end_date))}<br>
    Shift: ${esc(a.shift || '—')} · Crew: ${a.crew_size ?? '—'} · Method: ${esc(a.method || '—')}
    ${a.notes ? `<br><span style="opacity:.85">${esc(a.notes.slice(0, 220))}${a.notes.length > 220 ? '…' : ''}</span>` : ''}
    ${conflict ? '<div class="tt-warn">⚠ Double-booked</div>' : ''}`;
}

export function attachGridEvents() {
  const w = wrap();
  w.addEventListener('mouseover', (e) => {
    const c = e.target.closest('.chip');
    if (!c) return;
    const a = state.assignments.find((x) => x.id === Number(c.dataset.id));
    if (!a) return;
    const t = tip(); t.innerHTML = tooltipHtml(a); t.hidden = false;
    const r = c.getBoundingClientRect();
    const left = Math.min(r.left, window.innerWidth - 330);
    const top = r.bottom + 6 + t.offsetHeight > window.innerHeight ? r.top - t.offsetHeight - 6 : r.bottom + 6;
    t.style.left = `${Math.max(left, 4)}px`; t.style.top = `${Math.max(top, 4)}px`;
  });
  w.addEventListener('mouseout', (e) => { if (e.target.closest('.chip')) tip().hidden = true; });
  w.addEventListener('scroll', () => { tip().hidden = true; }, { passive: true });
  w.addEventListener('click', (e) => {
    tip().hidden = true;
    if (state.mode === 'daily') { handleDailyClick(e); return; }
    const c = e.target.closest('.chip');
    if (c) { const a = state.assignments.find((x) => x.id === Number(c.dataset.id)); if (a) openAssignmentDetail(a); return; }
    const td = e.target.closest('td.week');
    if (td && canEdit()) {
      const wk = state.meta.weeks[Number(td.dataset.week)];
      openAssignmentModal(null, { technician_id: Number(td.dataset.tech), start_date: wk.start, end_date: wk.end });
    }
  });
}

/* ---------------- week list view (phone-friendly) */
export function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll('#view-mode button').forEach((b) => b.classList.toggle('active', b.dataset.mode === mode));
  document.getElementById('grid-wrap').hidden = mode === 'list';
  document.getElementById('list-view').hidden = mode !== 'list';
  if (mode === 'list') renderList();
  else if (state.meta) renderGrid();
}

export function renderList() {
  const el = document.getElementById('list-view');
  const weeks = state.meta.weeks;
  const idx = Math.min(Math.max(state.listWeek, 0), weeks.length - 1);
  const w = weeks[idx];
  const techs = state.techs.filter(techVisible);
  const cards = techs.map((t) => {
    const list = state.assignments.filter((a) => a.technician_id === t.id && a.start_date <= w.end && a.end_date >= w.start);
    return `<div class="card tech-card"><div class="row"><span class="tech-name">${esc(t.name)}</span>
      <span class="muted small">${esc(t.job_class_display)}</span></div>
      <div style="margin-top:6px">${list.length ? list.map((a) => chip(a, w)).join('') : '<span class="muted small">Unassigned this week</span>'}</div></div>`;
  }).join('');
  el.innerHTML = `<div class="toolbar"><button class="btn" data-prev>◀</button>
    <strong>Week ${w.number}: ${esc(fmtDate(w.start))} – ${esc(fmtDate(w.end))}</strong>
    <button class="btn" data-next>▶</button></div>${cards || '<div class="empty-state">No technicians match the filters.</div>'}
    <div class="banner" style="background:#2D3748;color:#fff;text-align:center;letter-spacing:.3em;font-weight:700">END OF WEEK</div>`;
  el.querySelector('[data-prev]').onclick = () => { state.listWeek = Math.max(idx - 1, 0); renderList(); };
  el.querySelector('[data-next]').onclick = () => { state.listWeek = Math.min(idx + 1, weeks.length - 1); renderList(); };
  el.onclick = (e) => {
    const c = e.target.closest('.chip');
    if (c) { const a = state.assignments.find((x) => x.id === Number(c.dataset.id)); if (a) openAssignmentDetail(a); }
  };
}
