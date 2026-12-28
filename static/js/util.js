import { state } from './state.js';

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export function h(html) {
  const t = document.createElement('template');
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

export function parseISO(iso) {
  const [y, m, d] = String(iso).slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d);
}
export function toISO(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
export const todayISO = () => toISO(new Date());
export function addDays(iso, n) { const d = parseISO(iso); d.setDate(d.getDate() + n); return toISO(d); }
export function daysBetween(a, b) { return Math.round((parseISO(b) - parseISO(a)) / 86400000); }

const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
export const dow = (iso) => DOW[parseISO(iso).getDay()];
export function shortDate(iso) {
  if (!iso) return '';
  return parseISO(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}
export function fmtDate(iso) {
  if (!iso) return '—';
  return parseISO(iso).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
}
export function fmtRange(a, b) { return a === b ? fmtDate(a) : `${fmtDate(a)} – ${fmtDate(b)}`; }

export function clientStyle(name) {
  const list = state.meta?.clients || [];
  const c = list.find((x) => x.name.toLowerCase() === String(name || '').toLowerCase())
    || list.find((x) => x.name === 'Other') || { color: '#52606D', text: '#FFFFFF' };
  return { bg: c.color, fg: c.text };
}

export function shiftShort(shift) {
  return ({ Days: 'D', Nights: 'N', 'Days/Nights': 'D/N' })[shift] || '';
}

/** Subtitle under a technician's name on the schedule: methods (+ offshore / ropes).
 *  The job class / department number is intentionally not shown here (display only; data unchanged). */
export function techSubtitle(t) {
  const parts = [(t.methods || []).filter(Boolean).join('/')];
  if (t.offshore) parts.push('OFF');
  if (t.ropes) parts.push('ROPES');
  return parts.filter(Boolean).join(' · ');
}

/** Technician label for pickers: "Name (job class)", or just "Name" when no job class is on file
 *  (so a blank job class never shows as empty parentheses). */
export function techLabel(t) {
  const jc = String(t?.job_class_display ?? '').trim();
  const nm = techName(t);
  return jc ? `${nm} (${jc})` : nm;
}

/** Split a stored name into [last, first]. "Last, First" is kept as entered; "First Last" uses the last word as the surname. */
export function splitName(name) {
  const raw = String(name ?? '').trim().replace(/\s+/g, ' ');
  if (!raw) return ['', ''];
  if (raw.includes(',')) {
    const i = raw.indexOf(',');
    return [raw.slice(0, i).trim(), raw.slice(i + 1).trim().replace(/\s+/g, ' ')];
  }
  const parts = raw.split(' ');
  if (parts.length === 1) return [parts[0], ''];
  return [parts[parts.length - 1], parts.slice(0, -1).join(' ')];
}

/** Display form of a technician name: last name first, e.g. "Alekszity, Marko". */
export function formatName(name) {
  const [last, first] = splitName(name);
  return last && first ? `${last}, ${first}` : (last || first);
}

/** Display name for a technician record (prefers the server-provided display_name). */
export function techName(t) {
  if (!t) return '';
  return t.display_name || formatName(t.name);
}

export function techById(id) { return state.techs.find((t) => t.id === Number(id)); }

export function options(list, selected, { blank } = {}) {
  const sel = new Set([].concat(selected ?? []).map(String));
  return (blank !== undefined ? `<option value="">${esc(blank)}</option>` : '') +
    list.map((v) => {
      const [val, label] = Array.isArray(v) ? v : [v, v];
      return `<option value="${esc(val)}" ${sel.has(String(val)) ? 'selected' : ''}>${esc(label)}</option>`;
    }).join('');
}

export function formToObject(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name || el.disabled) continue;
    if (el.type === 'checkbox') {
      if (el.dataset.multi) { (out[el.name] ||= []); if (el.checked) out[el.name].push(el.value); }
      else out[el.name] = el.checked;
    } else if (el.type === 'number') out[el.name] = el.value === '' ? null : Number(el.value);
    else if (el.type === 'date') out[el.name] = el.value || null;
    else out[el.name] = el.value;
  }
  return out;
}

export function downloadName(url) { const a = document.createElement('a'); a.href = url; a.click(); }
