import * as Haptics from 'expo-haptics';
import { useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, { FadeInDown, FadeOutDown } from 'react-native-reanimated';

import { PressableScale, Text } from '@/components/ui';
import { formatDuration } from '@/lib/units';
import { color, radius, space } from '@/theme/tokens';

/**
 * Rest timer driven by an absolute end time (restEndsAt), so it stays correct across
 * backgrounding and reloads — we never count down a number in memory.
 */
export function RestTimer({
  endsAt,
  totalSec,
  onChange,
}: {
  endsAt: number | null;
  totalSec: number;
  onChange: (endsAt: number | null, total?: number) => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  const buzzed = useRef<number | null>(null);

  useEffect(() => {
    if (!endsAt) return;
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, [endsAt]);

  const remaining = endsAt ? Math.max(0, (endsAt - now) / 1000) : 0;

  useEffect(() => {
    if (endsAt && remaining <= 0 && buzzed.current !== endsAt) {
      buzzed.current = endsAt;
      void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
      const t = setTimeout(() => onChange(null), 1500);
      return () => clearTimeout(t);
    }
  }, [endsAt, remaining, onChange]);

  if (!endsAt) return null;
  const pct = totalSec > 0 ? 1 - remaining / totalSec : 1;
  const over = remaining <= 0;

  return (
    <Animated.View entering={FadeInDown.duration(200)} exiting={FadeOutDown.duration(150)} style={styles.wrap}>
      <View style={styles.track}>
        <View style={[styles.fill, { width: `${Math.min(1, pct) * 100}%`, backgroundColor: over ? color.success : color.accent }]} />
      </View>
      <View style={styles.row}>
        <View>
          <Text variant="caption" tone="muted">
            {over ? 'GO' : 'REST'}
          </Text>
          <Text variant="number">{over ? '0:00' : formatDuration(remaining).padStart(4, '0')}</Text>
        </View>
        <View style={{ flexDirection: 'row', gap: space.sm }}>
          <PressableScale onPress={() => onChange(Math.max(Date.now(), endsAt - 15_000))} style={styles.btn}>
            <Text variant="label">−15</Text>
          </PressableScale>
          <PressableScale onPress={() => onChange(endsAt + 15_000, totalSec + 15)} style={styles.btn}>
            <Text variant="label">+15</Text>
          </PressableScale>
          <PressableScale onPress={() => onChange(null)} style={[styles.btn, { backgroundColor: color.accent }]}>
            <Text variant="label" style={{ color: color.accentText }}>
              Skip
            </Text>
          </PressableScale>
        </View>
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    backgroundColor: color.surfaceRaised,
    borderRadius: radius.lg,
    overflow: 'hidden',
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: color.border,
  },
  track: { height: 3, backgroundColor: color.border },
  fill: { height: 3 },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: space.md },
  btn: {
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    borderRadius: radius.pill,
    backgroundColor: color.surface,
    minWidth: 52,
    alignItems: 'center',
  },
});
