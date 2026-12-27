// Daily view: rows = technicians, columns = the days (Mon-Sun) of one selected week,
// or a single focused day. Clicking a day cell assigns a task for that day; the
// assignment dialog can extend it to a range of days.
import { canEdit, state } from './state.js';
import { assignmentMatches, techVisible } from './filters.js';
import { openAssignmentDetail, openAssignmentModal } from './modals.js';
import { addDays, clientStyle, daysBetween, dow, esc, fmtDate, parseISO, shiftShort, todayISO } from './util.js';

const wrap = () => document.getElementById('grid-wrap');

const clampWeek = (i) => Math.min(Math.max(i, 0), state.meta.weeks.length - 1);

export function weekOfDay(iso) {
  const w = state.meta.weeks;
  return clampWeek(Math.floor(daysBetween(w[0].start, iso) / 7));
}

const md = (iso) => `${parseISO(iso).getMonth() + 1}/${parseISO(iso).getDate()}`;

function dayChip(a, day) {
  const { bg, fg } = clientStyle(a.client);
  const conflict = state.conflictIds.has(a.id);
  const multi = a.start_date !== a.end_date;
  const span = multi ? `${dow(a.start_date)} ${md(a.start_date)}–${dow(a.end_date)} ${md(a.end_date)}` : '';
  const sub = [a.location, shiftShort(a.shift), a.method].filter(Boolean).join(' · ');
  return `<div class="chip ${conflict ? 'conflict' : ''} ${assignmentMatches(a) ? '' : 'dim'}" data-id="${a.id}" data-day="${day}"
      style="background:${bg};color:${fg}" title="${multi ? 'Part of ' + esc(span) : ''}">${conflict ? '⚠ ' : ''}<b>${esc(a.client)}</b>${sub ? `<span class="sub">${esc(sub)}</span>` : ''}${multi ? `<span class="sub span">${esc(span)}</span>` : ''}</div>`;
}

function onDay(techId, day) {
  return state.assignments
    .filter((a) => a.technician_id === techId && a.start_date <= day && a.end_date >= day)
    .sort((x, y) => x.start_date.localeCompare(y.start_date) || x.id - y.id);
}

export function renderDaily() {
  const weeks = state.meta.weeks;
  state.dailyWeek = clampWeek(state.dailyWeek ?? 0);
  const w = weeks[state.dailyWeek];
  if (state.dailyDay && !w.days.includes(state.dailyDay)) state.dailyDay = null;
  const days = state.dailyDay ? [state.dailyDay] : w.days;
  const today = todayISO();
  const techs = state.techs.filter(techVisible);
  const editable = canEdit();
  const single = !!state.dailyDay;

  const dayTabs = w.days.map((d) => `<button class="btn small ${state.dailyDay === d ? 'primary' : ''}" data-focus-day="${d}"
      title="Show only ${esc(fmtDate(d))}">${dow(d)} ${md(d)}</button>`).join('');

  const nav = `<div class="daily-nav toolbar">
      <button class="btn" data-daily-prev title="${single ? 'Previous day' : 'Previous week'}">◀</button>
      <strong class="daily-title">${single ? esc(fmtDate(state.dailyDay)) : `Week ${w.number}: ${esc(fmtDate(w.start))} – ${esc(fmtDate(w.end))}`}</strong>
      <button class="btn" data-daily-next title="${single ? 'Next day' : 'Next week'}">▶</button>
      <span class="daily-sep"></span>
      <div class="seg" id="daily-span">
        <button data-span="week" class="${single ? '' : 'active'}">Whole week</button>
        <button data-span="day" class="${single ? 'active' : ''}">Single day</button>
      </div>
      <div class="day-tabs">${dayTabs}</div>
    </div>`;

  const head = `<tr class="days"><th class="tech-col">Technician</th>${days.map((d) => `<th class="day ${d === today ? 'today' : ''} ${dow(d) === 'Sat' || dow(d) === 'Sun' ? 'weekend' : ''}"
      data-head-day="${d}" title="Focus on ${esc(fmtDate(d))}">${dow(d)}<br>${md(d)}</th>`).join('')}</tr>`;

  let body = '';
  for (const t of techs) {
    body += `<tr data-tech="${t.id}"><td class="tech-col"><div class="tech-name" data-tech-name="${t.id}">${esc(t.name)}</div>
      <div class="tech-meta">${esc(t.job_class_display)}${t.dual_class ? ' <span class="dual">DUAL</span>' : ''} · ${esc((t.methods || []).join('/'))}
      ${t.offshore ? ' · OFF' : ''}${t.ropes ? ' · ROPES' : ''}</div></td>`;
    for (const d of days) {
      const list = onDay(t.id, d);
      const conflict = list.length > 1 && list.some((a) => state.conflictIds.has(a.id));
      body += `<td class="day ${single ? 'single' : ''} ${editable ? 'editable' : ''} ${d === today ? 'today' : ''} ${conflict ? 'conflict' : ''}"
        data-day="${d}" data-tech="${t.id}">${list.map((a) => dayChip(a, d)).join('')}</td>`;
    }
    body += '</tr>';
  }
  if (!techs.length) {
    body = `<tr><td class="tech-col"></td><td colspan="${days.length}"><div class="empty-state">No technicians match the current filters.</div></td></tr>`;
  }
  const hint = editable ? `<div class="small muted daily-hint">Click a day to assign a task for that day (you can extend it to a range of days in the dialog). Click a task to view, edit or clear it for that day only.</div>` : '';
  wrap().innerHTML = `${nav}${hint}<table class="grid daily ${single ? 'single-day' : ''}"><thead>${head}</thead><tbody>${body}</tbody></table>`;

  const step = (dir) => {
    if (single) {
      const nd = addDays(state.dailyDay, dir);
      const wk = weeks[weekOfDay(nd)];
      if (!wk.days.includes(nd)) return; // outside the schedule
      state.dailyWeek = wk.index; state.dailyDay = nd;
    } else {
      state.dailyWeek = clampWeek(state.dailyWeek + dir);
    }
    renderDaily();
  };
  wrap().querySelector('[data-daily-prev]').onclick = () => step(-1);
  wrap().querySelector('[data-daily-next]').onclick = () => step(1);
  wrap().querySelectorAll('#daily-span button').forEach((b) => {
    b.onclick = () => {
      if (b.dataset.span === 'week') state.dailyDay = null;
      else if (!state.dailyDay) state.dailyDay = w.days.includes(today) ? today : w.days[0];
      renderDaily();
    };
  });
  wrap().querySelectorAll('[data-focus-day]').forEach((b) => {
    b.onclick = () => { state.dailyDay = state.dailyDay === b.dataset.focusDay ? null : b.dataset.focusDay; renderDaily(); };
  });
}

/** Click handling for the daily view (called from the grid's delegated click handler). */
export function handleDailyClick(e) {
  const c = e.target.closest('.chip');
  if (c) {
    const a = state.assignments.find((x) => x.id === Number(c.dataset.id));
    if (a) openAssignmentDetail(a, { day: c.dataset.day });
    return true;
  }
  const th = e.target.closest('th.day[data-head-day]');
  if (th) { state.dailyDay = th.dataset.headDay; renderDaily(); return true; }
  const td = e.target.closest('td.day');
  if (td && canEdit()) {
    const d = td.dataset.day;
    openAssignmentModal(null, { technician_id: Number(td.dataset.tech), start_date: d, end_date: d, daily: true });
    return true;
  }
  return !!td;
}
