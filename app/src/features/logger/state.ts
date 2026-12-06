/**
 * Logger state. Pure reducer + helpers so the tricky parts (init, forward-fill, set ops) are
 * testable without rendering. Side effects (outbox, haptics, persistence) live in useLogger.
 */
import type { PlanItem, Session } from '@/api/client';

export type SetType = 'working' | 'drop' | 'warmup';

export type Row = {
  id: string;
  set_index: number;
  set_type: SetType;
  load_kg: number;
  reps: number;
  done: boolean;
};

export type Block = { item: PlanItem; rows: Row[] };

export type LoggerState = {
  sessionId: string;
  blocks: Block[];
  restEndsAt: number | null;
  restTotalSec: number;
};

export type Action =
  | { type: 'edit'; b: number; r: number; field: 'load_kg' | 'reps'; value: number }
  | { type: 'toggle'; b: number; r: number; now: number }
  | { type: 'add'; b: number; setType: SetType; id: string }
  | { type: 'remove'; b: number; r: number }
  | { type: 'rest'; endsAt: number | null; total?: number }
  | { type: 'replace'; state: LoggerState }
  | { type: 'swapItem'; b: number; item: PlanItem; newId: () => string };

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

function defaultReps(item: PlanItem, i: number): number {
  const prev = item.previous?.[i]?.reps;
  if (prev != null && prev > 0) return clamp(prev, item.rep_min, item.rep_max);
  return item.rep_min;
}

function defaultLoad(item: PlanItem, i: number): number {
  if (item.load_kg != null) return item.load_kg;
  return item.previous?.[i]?.load_kg ?? item.previous?.[0]?.load_kg ?? 0;
}

/** Rows for one plan item: sets already logged, then fresh rows up to the planned count. */
export function blockFor(item: PlanItem, sets: Session['sets'], newId: () => string): Block {
  const logged: Row[] = sets
    .filter((s) => s.exercise_order === item.order && s.exercise_id === item.exercise_id)
    .sort((a, b) => a.set_index - b.set_index)
    .map((s) => ({
      id: s.id,
      set_index: s.set_index,
      set_type: (s.set_type ?? 'working') as SetType,
      load_kg: s.load_kg,
      reps: s.reps,
      done: true,
    }));
  const usedIdx = new Set(logged.map((r) => r.set_index));
  const rows = [...logged];
  for (let i = 0; rows.filter((r) => r.set_type === 'working').length < item.sets; i++) {
    if (usedIdx.has(i)) continue;
    rows.push({
      id: newId(),
      set_index: i,
      set_type: 'working',
      load_kg: defaultLoad(item, i),
      reps: defaultReps(item, i),
      done: false,
    });
  }
  rows.sort((a, b) => a.set_index - b.set_index);
  return { item, rows };
}

export function initState(session: Session, newId: () => string): LoggerState {
  const blocks = session.plan
    .slice()
    .sort((a, b) => a.order - b.order)
    .map((item) => blockFor(item, session.sets, newId));
  return { sessionId: session.id, blocks, restEndsAt: null, restTotalSec: 0 };
}

function updateBlock(state: LoggerState, b: number, fn: (block: Block) => Block): LoggerState {
  return { ...state, blocks: state.blocks.map((blk, i) => (i === b ? fn(blk) : blk)) };
}

export function reducer(state: LoggerState, a: Action): LoggerState {
  switch (a.type) {
    case 'replace':
      return a.state;
    case 'swapItem':
      // The server dropped the old lift's sets, so the new block starts fresh.
      return updateBlock(state, a.b, () => blockFor(a.item, [], a.newId));
    case 'rest':
      return { ...state, restEndsAt: a.endsAt, restTotalSec: a.total ?? state.restTotalSec };
    case 'edit':
      return updateBlock(state, a.b, (blk) => {
        const rows = blk.rows.map((row, i) => {
          if (i === a.r) return { ...row, [a.field]: a.value };
          // Forward-fill: later, not-yet-done working sets follow the edit.
          if (i > a.r && !row.done && row.set_type === blk.rows[a.r].set_type && row[a.field] === blk.rows[a.r][a.field]) {
            return { ...row, [a.field]: a.value };
          }
          return row;
        });
        return { ...blk, rows };
      });
    case 'toggle':
      return updateBlock(state, a.b, (blk) => ({
        ...blk,
        rows: blk.rows.map((row, i) => (i === a.r ? { ...row, done: !row.done } : row)),
      }));
    case 'add':
      return updateBlock(state, a.b, (blk) => {
        const last = blk.rows[blk.rows.length - 1];
        const nextIndex = blk.rows.reduce((m, r) => Math.max(m, r.set_index), -1) + 1;
        const load = last ? (a.setType === 'drop' ? roundTo(last.load_kg * 0.8, blk.item.load_increment_kg) : last.load_kg) : defaultLoad(blk.item, 0);
        const row: Row = {
          id: a.id,
          set_index: nextIndex,
          set_type: a.setType,
          load_kg: load,
          reps: last?.reps ?? defaultReps(blk.item, 0),
          done: false,
        };
        return { ...blk, rows: [...blk.rows, row] };
      });
    case 'remove':
      return updateBlock(state, a.b, (blk) => ({ ...blk, rows: blk.rows.filter((_, i) => i !== a.r) }));
  }
}

export function roundTo(v: number, step: number): number {
  if (step <= 0) return v;
  return Math.round(Math.round(v / step) * step * 100) / 100;
}

export function progressOf(state: LoggerState): { done: number; total: number } {
  let done = 0;
  let total = 0;
  for (const b of state.blocks) {
    for (const r of b.rows) {
      if (r.set_type === 'warmup') continue;
      total++;
      if (r.done) done++;
    }
  }
  return { done, total };
}

/** Rest only after the last exercise of a superset round. */
export function shouldRest(state: LoggerState, b: number): boolean {
  const g = state.blocks[b].item.superset_group;
  if (g == null) return true;
  const next = state.blocks[b + 1];
  return !next || next.item.superset_group !== g;
}
