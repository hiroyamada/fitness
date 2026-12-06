import { router } from 'expo-router';
import { memo } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, { FadeIn, FadeOut, LinearTransition } from 'react-native-reanimated';

import { Card, PressableScale, Text, ui } from '@/components/ui';
import { formatLoad, num, repRange, stepFor, toDisplay, type Unit } from '@/lib/units';
import { color, radius, space } from '@/theme/tokens';

import type { NumPadRequest } from './NumPad';
import type { Block, Row } from './state';

type Props = {
  block: Block;
  b: number;
  unit: Unit;
  inSuperset: boolean;
  onEdit: (b: number, r: number, field: 'load_kg' | 'reps', v: number) => void;
  onToggle: (b: number, r: number) => void;
  onAdd: (b: number, type: 'working' | 'drop') => void;
  onRemove: (b: number, r: number) => void;
  onReplace: (b: number) => void;
  openPad: (req: NumPadRequest) => void;
};

function ExerciseCardImpl({ block, b, unit, inSuperset, onEdit, onToggle, onAdd, onRemove, onReplace, openPad }: Props) {
  const { item, rows } = block;
  const weighted = !(item.is_bodyweight && (item.load_kg ?? 0) === 0);
  const allDone = rows.length > 0 && rows.every((r) => r.done);
  const step = stepFor(item.load_increment_kg, unit);
  let working = 0;

  function padLoad(r: number, row: Row) {
    openPad({
      title: `${item.name} · weight`,
      value: Number(num(toDisplay(row.load_kg, unit), 2)),
      suffix: unit,
      step,
      decimals: true,
      onDone: (v) => onEdit(b, r, 'load_kg', unit === 'kg' ? v : Math.round(v * 0.45359237 * 100) / 100),
    });
  }

  function padReps(r: number, row: Row) {
    openPad({
      title: `${item.name} · ${item.is_timed ? 'seconds' : 'reps'}`,
      value: row.reps,
      suffix: item.is_timed ? 's' : 'reps',
      step: item.is_timed ? 5 : 1,
      decimals: false,
      onDone: (v) => onEdit(b, r, 'reps', Math.round(v)),
    });
  }

  return (
    <Card style={[styles.card, inSuperset && styles.superset, allDone && { borderColor: color.success }]}>
      <PressableScale haptic="none" onPress={() => router.push(`/exercise/${item.exercise_id}`)}>
        <View style={ui.between}>
          <View style={{ flex: 1, gap: 2 }}>
            {inSuperset ? (
              <Text variant="caption" tone="accent">
                SUPERSET
              </Text>
            ) : null}
            <Text variant="title" numberOfLines={2}>
              {item.name}
            </Text>
            <Text variant="caption" tone="muted">
              {item.sets} × {repRange(item.rep_min, item.rep_max, item.is_timed)} · RIR {item.target_rir} · rest{' '}
              {item.rest_sec}s
              {item.load_kg == null ? ' · pick a starting weight' : ''}
            </Text>
            {item.notes ? (
              <Text variant="caption" tone="faint">
                {item.notes}
              </Text>
            ) : null}
          </View>
          <PressableScale onPress={() => onReplace(b)} style={styles.replaceBtn} accessibilityLabel={`Replace ${item.name}`}>
            <Text variant="label" tone="muted">
              ⇄ Replace
            </Text>
          </PressableScale>
        </View>
      </PressableScale>

      <View style={styles.headerRow}>
        <Text variant="caption" tone="faint" style={styles.cIdx}>
          SET
        </Text>
        <Text variant="caption" tone="faint" style={styles.cPrev}>
          PREVIOUS
        </Text>
        {weighted ? (
          <Text variant="caption" tone="faint" style={styles.cVal}>
            {unit.toUpperCase()}
          </Text>
        ) : null}
        <Text variant="caption" tone="faint" style={styles.cVal}>
          {item.is_timed ? 'SEC' : 'REPS'}
        </Text>
        <View style={styles.cCheck} />
      </View>

      {rows.map((row, r) => {
        const label = row.set_type === 'drop' ? 'D' : row.set_type === 'warmup' ? 'W' : String(++working);
        const prev = row.set_type === 'working' ? item.previous?.[working - 1] : undefined;
        return (
          <Animated.View key={row.id} entering={FadeIn.duration(180)} exiting={FadeOut.duration(120)} layout={LinearTransition.duration(180)}>
            <PressableScale
              haptic="none"
              onLongPress={() => onRemove(b, r)}
              delayLongPress={450}
              style={[styles.row, row.done && styles.rowDone]}
              accessibilityHint="Long-press to remove this set">
              <Text variant="label" tone={row.set_type === 'working' ? 'muted' : 'accent'} style={styles.cIdx}>
                {label}
              </Text>
              <Text variant="caption" tone="faint" style={styles.cPrev} numberOfLines={1}>
                {prev ? `${weighted ? formatLoad(prev.load_kg, unit, false) + ' × ' : ''}${prev.reps}` : '—'}
              </Text>
              {weighted ? (
                <PressableScale haptic="none" onPress={() => padLoad(r, row)} style={[styles.cell, styles.cVal]} accessibilityLabel={`Weight set ${label}`}>
                  <Text variant="body" style={styles.cellText}>
                    {formatLoad(row.load_kg, unit, false)}
                  </Text>
                </PressableScale>
              ) : null}
              <PressableScale haptic="none" onPress={() => padReps(r, row)} style={[styles.cell, styles.cVal]} accessibilityLabel={`Reps set ${label}`}>
                <Text variant="body" style={styles.cellText}>
                  {row.reps}
                </Text>
              </PressableScale>
              <PressableScale
                haptic="none"
                onPress={() => onToggle(b, r)}
                style={[styles.check, row.done && styles.checkOn]}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: row.done }}
                accessibilityLabel={`Complete set ${label}`}>
                <Text variant="label" style={{ color: row.done ? color.accentText : color.textFaint }}>
                  ✓
                </Text>
              </PressableScale>
            </PressableScale>
          </Animated.View>
        );
      })}

      <View style={[ui.row, { justifyContent: 'center', gap: space.lg }]}>
        <PressableScale onPress={() => onAdd(b, 'working')} style={styles.addBtn}>
          <Text variant="label" tone="muted">
            + Set
          </Text>
        </PressableScale>
        {weighted ? (
          <PressableScale onPress={() => onAdd(b, 'drop')} style={styles.addBtn}>
            <Text variant="label" tone="muted">
              + Drop set
            </Text>
          </PressableScale>
        ) : null}
      </View>
    </Card>
  );
}

export const ExerciseCard = memo(ExerciseCardImpl);

const styles = StyleSheet.create({
  card: { gap: space.sm },
  superset: { borderLeftWidth: 3, borderLeftColor: color.accent },
  headerRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.xs, marginTop: space.xs },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingVertical: 6,
    paddingHorizontal: space.xs,
    borderRadius: radius.md,
  },
  rowDone: { backgroundColor: 'rgba(198,255,61,0.07)' },
  cIdx: { width: 28, textAlign: 'center' },
  cPrev: { flex: 1 },
  cVal: { width: 72 },
  cCheck: { width: 44 },
  cell: {
    height: 40,
    borderRadius: radius.sm,
    backgroundColor: color.surfaceRaised,
    alignItems: 'center',
    justifyContent: 'center',
  },
  cellText: { fontWeight: '700', fontVariant: ['tabular-nums'] },
  check: {
    width: 44,
    height: 40,
    borderRadius: radius.sm,
    backgroundColor: color.surfaceRaised,
    alignItems: 'center',
    justifyContent: 'center',
  },
  checkOn: { backgroundColor: color.accent },
  replaceBtn: {
    alignSelf: 'flex-start',
    paddingVertical: 6,
    paddingHorizontal: space.sm,
    borderRadius: radius.pill,
    backgroundColor: color.surfaceRaised,
  },
  addBtn: { paddingVertical: space.sm, paddingHorizontal: space.md },
});
