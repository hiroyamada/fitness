import { useState } from 'react';
import { type LayoutChangeEvent, StyleSheet, View } from 'react-native';
import Svg, { Circle, Defs, LinearGradient, Path, Stop } from 'react-native-svg';

import { Text } from '@/components/ui';
import { color, radius, space } from '@/theme/tokens';

function path(values: number[], w: number, h: number, pad = 4) {
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => [
    values.length === 1 ? w / 2 : pad + (i * (w - 2 * pad)) / (values.length - 1),
    pad + (h - 2 * pad) * (1 - (v - min) / span),
  ]);
  const d = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
  return { d, pts };
}

export function Sparkline({
  values,
  up = values.length > 1 && values[values.length - 1] > values[0],
  width = 84,
  height = 28,
}: {
  values: number[];
  /** Highlight as improving. Defaults to last point above first. */
  up?: boolean;
  width?: number;
  height?: number;
}) {
  if (values.length < 2) return <View style={{ width, height }} />;
  const { d, pts } = path(values, width, height, 3);
  const stroke = up ? color.accent : color.textMuted;
  const [lx, ly] = pts[pts.length - 1];
  return (
    <Svg width={width} height={height}>
      <Path d={d} stroke={stroke} strokeWidth={2} fill="none" strokeLinejoin="round" strokeLinecap="round" />
      <Circle cx={lx} cy={ly} r={2.5} fill={stroke} />
    </Svg>
  );
}

/** Responsive area/line chart with min/max labels. */
export function LineChart({ values, height = 160, format = String }: { values: number[]; height?: number; format?: (v: number) => string }) {
  const [w, setW] = useState(0);
  const onLayout = (e: LayoutChangeEvent) => setW(e.nativeEvent.layout.width);
  if (values.length === 0) {
    return (
      <View style={[styles.empty, { height }]}>
        <Text tone="faint">No data yet</Text>
      </View>
    );
  }
  const { d, pts } = w ? path(values, w, height, 8) : { d: '', pts: [] };
  const area = pts.length ? `${d} L${pts[pts.length - 1][0]},${height} L${pts[0][0]},${height} Z` : '';
  return (
    <View onLayout={onLayout} style={{ height }}>
      {w ? (
        <Svg width={w} height={height}>
          <Defs>
            <LinearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
              <Stop offset="0" stopColor={color.accent} stopOpacity={0.25} />
              <Stop offset="1" stopColor={color.accent} stopOpacity={0} />
            </LinearGradient>
          </Defs>
          <Path d={area} fill="url(#fill)" />
          <Path d={d} stroke={color.accent} strokeWidth={2.5} fill="none" strokeLinejoin="round" />
          {pts.length ? <Circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r={4} fill={color.accent} /> : null}
        </Svg>
      ) : null}
      <View style={styles.axis} pointerEvents="none">
        <Text variant="caption" tone="faint">
          {format(Math.max(...values))}
        </Text>
        <Text variant="caption" tone="faint">
          {format(Math.min(...values))}
        </Text>
      </View>
    </View>
  );
}

/** Horizontal bar with an optional target marker (e.g. this week vs 4-week average). */
export function BarRow({ label, value, max, marker, suffix = '' }: { label: string; value: number; max: number; marker?: number; suffix?: string }) {
  const pct = max > 0 ? Math.min(1, value / max) : 0;
  const mpct = marker != null && max > 0 ? Math.min(1, marker / max) : null;
  return (
    <View style={{ gap: 6 }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Text variant="label">{label}</Text>
        <Text variant="label" tone="muted">
          {Math.round(value * 10) / 10}
          {suffix}
        </Text>
      </View>
      <View style={styles.track}>
        <View style={[styles.fill, { width: `${pct * 100}%` }]} />
        {mpct != null ? <View style={[styles.marker, { left: `${mpct * 100}%` }]} /> : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  empty: { alignItems: 'center', justifyContent: 'center', borderRadius: radius.md, backgroundColor: color.surfaceRaised },
  axis: { position: 'absolute', right: 0, top: 0, bottom: 0, justifyContent: 'space-between', paddingVertical: space.xs },
  track: { height: 8, borderRadius: radius.pill, backgroundColor: color.surfaceRaised, overflow: 'visible' },
  fill: { height: 8, borderRadius: radius.pill, backgroundColor: color.accent },
  marker: { position: 'absolute', top: -3, width: 2, height: 14, marginLeft: -1, backgroundColor: color.text, opacity: 0.6 },
});
