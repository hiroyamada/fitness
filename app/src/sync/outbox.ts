/**
 * Offline-first write queue for logged sets.
 *
 * The phone is the source of truth during a workout: every set change is written to local
 * state immediately and queued here. The queue is persisted, coalesced per set id, and
 * flushed in order with backoff. Server endpoints are idempotent (PUT by client UUID), so
 * replays after a crash or a dropped connection are safe.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';
import { AppState } from 'react-native';

import { api, type SetIn } from '@/api/client';

type Op =
  | { kind: 'put'; sessionId: string; setId: string; body: SetIn }
  | { kind: 'delete'; sessionId: string; setId: string };

const KEY = 'overload.outbox.v1';
const MAX_BACKOFF_MS = 30_000;

let queue: Op[] = [];
let loaded = false;
let flushing = false;
let backoff = 1000;
let timer: ReturnType<typeof setTimeout> | null = null;
const listeners = new Set<(pending: number) => void>();

async function load() {
  if (loaded) return;
  loaded = true;
  try {
    const raw = await AsyncStorage.getItem(KEY);
    if (raw) queue = [...(JSON.parse(raw) as Op[]), ...queue];
  } catch {
    // corrupted storage: start empty rather than crash the logger
  }
}

async function persist() {
  await AsyncStorage.setItem(KEY, JSON.stringify(queue));
  listeners.forEach((l) => l(queue.length));
}

export async function enqueue(op: Op) {
  await load();
  // Coalesce: only the latest operation per set matters.
  queue = queue.filter((q) => !(q.sessionId === op.sessionId && q.setId === op.setId));
  queue.push(op);
  await persist();
  void flush();
}

async function send(op: Op): Promise<boolean> {
  try {
    const params = { path: { session_id: op.sessionId, set_id: op.setId } };
    const res =
      op.kind === 'put'
        ? await api.PUT('/sessions/{session_id}/sets/{set_id}', { params, body: op.body })
        : await api.DELETE('/sessions/{session_id}/sets/{set_id}', { params });
    // 4xx (other than timeout/429) will never succeed on retry; drop it rather than wedge the queue.
    if (!res.response.ok && res.response.status >= 500) return false;
    if (!res.response.ok && [408, 429].includes(res.response.status)) return false;
    return true;
  } catch {
    return false; // network error
  }
}

export async function flush(): Promise<boolean> {
  await load();
  if (flushing) return queue.length === 0;
  flushing = true;
  try {
    while (queue.length) {
      const ok = await send(queue[0]);
      if (!ok) {
        schedule();
        return false;
      }
      queue.shift();
      backoff = 1000;
      await persist();
    }
    return true;
  } finally {
    flushing = false;
  }
}

function schedule() {
  if (timer) return;
  timer = setTimeout(() => {
    timer = null;
    void flush();
  }, backoff);
  backoff = Math.min(backoff * 2, MAX_BACKOFF_MS);
}

/** Flush everything for a session before finishing it. */
export async function drain(sessionId: string): Promise<boolean> {
  await flush();
  return !queue.some((q) => q.sessionId === sessionId);
}

export function subscribe(fn: (pending: number) => void): () => void {
  listeners.add(fn);
  void load().then(() => fn(queue.length));
  return () => listeners.delete(fn);
}

AppState.addEventListener('change', (s) => {
  if (s === 'active') void flush();
});
