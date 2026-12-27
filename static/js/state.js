// Shared client-side store + tiny event bus.
import { api } from './api.js';

export const state = {
  meta: null,
  techs: [],
  assignments: [],
  conflicts: [],
  conflictIds: new Set(),
  filters: {
    clients: new Set(), methods: new Set(), certs: new Set(),
    field: 'any', search: '', hideEmpty: true, conflictsOnly: false,
  },
  mode: 'grid',
  listWeek: 0,
  dailyWeek: 0,
  dailyDay: null,   // ISO date when the daily view is focused on one day, else null (whole week)
};

const listeners = {};
export function on(evt, fn) { (listeners[evt] ||= []).push(fn); }
export function emit(evt, data) { (listeners[evt] || []).forEach((fn) => fn(data)); }

export const canEdit = () => !!state.meta?.can_edit;
export const isAdmin = () => !!state.meta?.is_admin;

export async function loadMeta() { state.meta = await api.get('/api/meta'); return state.meta; }
export async function loadTechs() { state.techs = await api.get('/api/technicians'); emit('techs'); }
export async function loadSchedule() {
  const [assignments, conflicts] = await Promise.all([api.get('/api/assignments'), api.get('/api/conflicts')]);
  state.assignments = assignments;
  state.conflicts = conflicts;
  state.conflictIds = new Set(conflicts.flatMap((c) => [c.a_id, c.b_id]));
  emit('schedule');
}
