/**
 * Design tokens. Every component reads from here; nothing hard-codes a colour,
 * spacing or duration. Dark-first.
 */

export const color = {
  bg: '#0B0B0F',
  surface: '#16161C',
  surfaceRaised: '#1F1F27',
  border: '#2A2A34',
  text: '#F5F5F7',
  textMuted: '#9A9AA6',
  textFaint: '#5E5E6A',
  accent: '#C6FF3D', // primary action, progress
  accentText: '#0B0B0F',
  success: '#3DDC97',
  warning: '#FFB547',
  danger: '#FF5C5C',
} as const;

/** 4-pt grid. */
export const space = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
  xxxl: 48,
} as const;

export const radius = {
  sm: 8,
  md: 14,
  lg: 20,
  pill: 999,
} as const;

export const type = {
  display: { fontSize: 34, lineHeight: 40, fontWeight: '800', letterSpacing: -0.8 },
  title: { fontSize: 22, lineHeight: 28, fontWeight: '700', letterSpacing: -0.3 },
  body: { fontSize: 16, lineHeight: 22, fontWeight: '500' },
  label: { fontSize: 13, lineHeight: 18, fontWeight: '600', letterSpacing: 0.2 },
  caption: { fontSize: 12, lineHeight: 16, fontWeight: '500' },
  number: { fontSize: 28, lineHeight: 32, fontWeight: '800', fontVariant: ['tabular-nums'] },
} as const;

export const motion = {
  fast: 120,
  base: 200,
  slow: 300,
  pressScale: 0.97,
  spring: { damping: 18, stiffness: 260, mass: 0.6 },
} as const;
