import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Haptics from 'expo-haptics';
import { useCallback, useEffect, useRef, useState } from 'react';

import type { PlanItem, Session } from '@/api/client';
import { uuid } from '@/lib/uuid';
import { enqueue, subscribe } from '@/sync/outbox';

import { initState, reducer, shouldRest, type Action, type LoggerState, type Row, type SetType } from './state';

const storageKey = (id: string) => `overload.logger.${id}`;

export async function clearLoggerState(sessionId: string) {
  await AsyncStorage.removeItem(storageKey(sessionId));
}

function toBody(state: LoggerState, b: number, row: Row) {
  const item = state.blocks[b].item;
  return {
    exercise_id: item.exercise_id,
    exercise_order: item.order,
    set_index: row.set_index,
    set_type: row.set_type,
    load_kg: row.load_kg,
    reps: row.reps,
    superset_group: item.superset_group ?? null,
    completed_at: new Date().toISOString(),
  };
}

/**
 * The ref is the source of truth (so rapid taps never read stale state); React state mirrors it
 * for rendering. Every transition goes through `commit`, which also persists locally.
 */
export function useLogger(session: Session | undefined) {
  const ref = useRef<LoggerState | null>(null);
  const [state, setState] = useState<LoggerState | null>(null);
  const [pending, setPending] = useState(0);

  const commit = useCallback((next: LoggerState) => {
    ref.current = next;
    setState(next);
    void AsyncStorage.setItem(storageKey(next.sessionId), JSON.stringify(next));
  }, []);

  const apply = useCallback(
    (a: Action): LoggerState | null => {
      if (!ref.current) return null;
      const next = reducer(ref.current, a);
      commit(next);
      return next;
    },
    [commit],
  );

  // Load: prefer the locally persisted state (has un-synced edits), else build from server.
  const sessionId = session?.id;
  useEffect(() => {
    if (!session || ref.current?.sessionId === session.id) return;
    let cancelled = false;
    void (async () => {
      let initial: LoggerState | null = null;
      try {
        const raw = await AsyncStorage.getItem(storageKey(session.id));
        if (raw) initial = JSON.parse(raw) as LoggerState;
      } catch {
        initial = null;
      }
      if (!cancelled) commit(initial ?? initState(session, uuid));
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- (re)initialise only when the session id changes
  }, [sessionId, commit]);

  useEffect(() => subscribe(setPending), []);

  const edit = useCallback(
    (b: number, r: number, field: 'load_kg' | 'reps', value: number) => {
      const next = apply({ type: 'edit', b, r, field, value });
      const row = next?.blocks[b].rows[r];
      if (next && row?.done) {
        void enqueue({ kind: 'put', sessionId: next.sessionId, setId: row.id, body: toBody(next, b, row) });
      }
    },
    [apply],
  );

  const toggle = useCallback(
    (b: number, r: number) => {
      const next = apply({ type: 'toggle', b, r, now: Date.now() });
      if (!next) return;
      const row = next.blocks[b].rows[r];
      if (row.done) {
        void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
        void enqueue({ kind: 'put', sessionId: next.sessionId, setId: row.id, body: toBody(next, b, row) });
        const restSec = next.blocks[b].item.rest_sec;
        if (restSec > 0 && shouldRest(next, b)) {
          apply({ type: 'rest', endsAt: Date.now() + restSec * 1000, total: restSec });
        }
      } else {
        void Haptics.selectionAsync();
        void enqueue({ kind: 'delete', sessionId: next.sessionId, setId: row.id });
      }
    },
    [apply],
  );

  const addSet = useCallback(
    (b: number, setType: SetType = 'working') => {
      void Haptics.selectionAsync();
      apply({ type: 'add', b, setType, id: uuid() });
    },
    [apply],
  );

  const removeRow = useCallback(
    (b: number, r: number) => {
      const cur = ref.current;
      const row = cur?.blocks[b].rows[r];
      if (cur && row?.done) void enqueue({ kind: 'delete', sessionId: cur.sessionId, setId: row.id });
      apply({ type: 'remove', b, r });
    },
    [apply],
  );

  const setRest = useCallback(
    (endsAt: number | null, total?: number) => {
      apply({ type: 'rest', endsAt, total });
    },
    [apply],
  );

  const swapItem = useCallback(
    (b: number, item: PlanItem) => {
      apply({ type: 'swapItem', b, item, newId: uuid });
    },
    [apply],
  );

  return { state, pending, edit, toggle, addSet, removeRow, setRest, swapItem };
}
