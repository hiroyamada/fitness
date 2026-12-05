export type Unit = 'kg' | 'lbs';

const KG_PER_LB = 0.45359237;

export const toDisplay = (kg: number, unit: Unit) => (unit === 'kg' ? kg : kg / KG_PER_LB);
export const fromDisplay = (v: number, unit: Unit) =>
  Math.round((unit === 'kg' ? v : v * KG_PER_LB) * 100) / 100;

/** Trim to at most one decimal, drop trailing .0 */
export function num(v: number, decimals = 1): string {
  const f = 10 ** decimals;
  return String(Math.round(v * f) / f);
}

export function formatLoad(kg: number | null | undefined, unit: Unit, withUnit = true): string {
  if (kg == null) return '—';
  const v = num(toDisplay(kg, unit));
  return withUnit ? `${v} ${unit}` : v;
}

/** Plate step in the display unit (2.5 kg -> 5 lbs). */
export function stepFor(incrementKg: number, unit: Unit): number {
  if (unit === 'kg') return incrementKg;
  return Math.max(2.5, Math.round(incrementKg / KG_PER_LB / 2.5) * 2.5);
}

export function formatDuration(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h) return `${h}h ${m}m`;
  return m ? `${m}:${String(r).padStart(2, '0')}` : `${r}s`;
}

export function formatVolume(kg: number, unit: Unit): string {
  const v = toDisplay(kg, unit);
  return v >= 10000 ? `${num(v / 1000)}k ${unit}` : `${Math.round(v)} ${unit}`;
}

export function repRange(min: number, max: number, timed = false): string {
  const r = min === max ? `${min}` : `${min}–${max}`;
  return timed ? `${r}s` : r;
}

export function muscleLabel(m: string): string {
  return m.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function relativeDay(iso: string): string {
  const d = new Date(iso);
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  if (days <= 0) return 'Today';
  if (days === 1) return 'Yesterday';
  if (days < 7) return `${days} days ago`;
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}
