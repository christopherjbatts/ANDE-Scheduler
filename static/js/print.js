// Print preview that mirrors the original call-out schedule: one block per Monday-Sunday week,
// technician rows x day columns, END OF WEEK marker column + divider after every week.
import { state } from './state.js';
import { techVisible } from './filters.js';
import { currentWeekIndex } from './grid.js';
import { clientStyle, dow, esc, fmtDate, options, parseISO, techName } from './util.js';

function weekBlock(w) {
  const techs = state.techs.filter(techVisible);
  const head = w.days.map((d) => `<th>${dow(d)}<br>${parseISO(d).getMonth() + 1}/${parseISO(d).getDate()}</th>`).join('');
  const rows = techs.map((t) => {
    const cells = w.days.map((d) => {
      const list = state.assignments.filter((a) => a.technician_id === t.id && a.start_date <= d && a.end_date >= d);
      if (!list.length) return '<td class="cell"></td>';
      const { bg, fg } = clientStyle(list[0].client);
      const conflict = list.length > 1 ? 'outline:2px solid #C53030;outline-offset:-2px;' : '';
      return `<td class="cell" style="background:${bg};color:${fg};${conflict}">${list.map((a) =>
        `<span class="c">${esc(a.client)}</span>${esc([a.location, a.shift, a.method].filter(Boolean).join(' · '))}`).join('<hr style="margin:2px 0">')}</td>`;
    }).join('');
    return `<tr><td class="tname">${esc(techName(t))}</td><td>${esc(t.job_class_display)}</td>${cells}<td class="eowcol"></td></tr>`;
  }).join('');
  return `<div class="callout-page">
    <div class="callout-head"><img src="/static/img/acuren_logo.png" alt="Acuren">
      <div><div class="h1">ANDE Equipment Services – Houston Area Operations</div><div class="h2">Call-Out Schedule</div></div>
      <div class="right"><b>Week ${w.number}</b><br>${esc(fmtDate(w.start))} – ${esc(fmtDate(w.end))}</div></div>
    <table class="callout"><thead><tr><th class="techh">Technician</th><th class="jc">Class</th>${head}<th class="eowcol"><span>END OF WEEK</span></th></tr></thead>
      <tbody>${rows}</tbody></table>
    <div class="eow-divider">END OF WEEK</div>
    <div class="callout-foot"><span>Printed ${esc(new Date().toLocaleString())} by ${esc(state.meta.user.display_name || state.meta.user.username)}</span>
      <span>Printed copies are uncontrolled – check the live schedule for changes.</span></div></div>`;
}

export function openPrintPreview() {
  const root = document.getElementById('print-root');
  const weeks = state.meta.weeks;
  const cur = currentWeekIndex();
  const opts = weeks.map((w) => [w.index, `Wk ${w.number}: ${w.label}`]);
  let from = cur; let to = Math.min(cur + 1, weeks.length - 1);
  root.hidden = false;
  root.className = 'print-overlay';
  const render = () => {
    root.innerHTML = `<div class="print-toolbar"><strong>Print preview – call-out schedule</strong>
        <label>From <select data-from>${options(opts, from)}</select></label>
        <label>To <select data-to>${options(opts, to)}</select></label>
        <span class="small" style="opacity:.8">Uses the current schedule filters · landscape recommended</span>
        <span class="spacer" style="flex:1"></span>
        <button class="btn" data-print>🖨 Print</button><button class="btn" data-close>Close</button></div>
      <div class="print-pages">${weeks.slice(Math.min(from, to), Math.max(from, to) + 1).map(weekBlock).join('')}</div>`;
    root.querySelector('[data-from]').onchange = (e) => { from = Number(e.target.value); render(); };
    root.querySelector('[data-to]').onchange = (e) => { to = Number(e.target.value); render(); };
    root.querySelector('[data-close]').onclick = close;
    root.querySelector('[data-print]').onclick = () => {
      document.body.classList.add('printing');
      window.print();
    };
  };
  const close = () => { root.hidden = true; root.innerHTML = ''; document.body.classList.remove('printing'); };
  window.addEventListener('afterprint', () => document.body.classList.remove('printing'));
  render();
}
