import { useQueryClient } from '@tanstack/react-query';
import * as Haptics from 'expo-haptics';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef } from 'react';
import { View } from 'react-native';
import Animated, { FadeInDown, ZoomIn } from 'react-native-reanimated';

import type { Change } from '@/api/client';
import { Badge, Button, Card, ErrorCard, Screen, SectionHeader, Skeleton, Stat, Text, ui } from '@/components/ui';
import { invalidateAfterFinish, useFinish, useUnit } from '@/lib/queries';
import { formatDuration, formatLoad, formatVolume, repRange, type Unit } from '@/lib/units';
import { color, space } from '@/theme/tokens';

const BADGES: Record<string, { label: string; tone: 'accent' | 'success' | 'warning' | 'muted' | 'danger' }> = {
  increase_load: { label: 'WEIGHT UP', tone: 'accent' },
  increase_reps: { label: 'REPS UP', tone: 'accent' },
  chase_reps: { label: 'ADD REPS', tone: 'success' },
  hold: { label: 'HOLD', tone: 'warning' },
  deload: { label: 'BACK OFF', tone: 'danger' },
  calibrated: { label: 'CALIBRATED', tone: 'success' },
  deload_week: { label: 'DELOAD', tone: 'muted' },
  skipped: { label: 'SKIPPED', tone: 'muted' },
};

function target(c: Change['after'], unit: Unit): string {
  const load = c.load_kg == null ? '—' : c.load_kg === 0 ? 'BW' : formatLoad(c.load_kg, unit);
  return `${load} × ${repRange(c.rep_min, c.rep_max)}`;
}

export default function Summary() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const unit = useUnit();
  const qc = useQueryClient();
  const finish = useFinish(id);
  const celebrated = useRef(false);

  useEffect(() => {
    if (finish.data) {
      invalidateAfterFinish(qc);
      if (finish.data.prs.length && !celebrated.current) {
        celebrated.current = true;
        void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      }
    }
  }, [finish.data, qc]);

  if (finish.error) {
    return (
      <Screen title="Summary">
        <ErrorCard error={finish.error} onRetry={() => void finish.refetch()} />
        <Button label="Done" variant="secondary" onPress={() => router.replace('/')} />
      </Screen>
    );
  }
  if (!finish.data) {
    return (
      <Screen title="Finishing…">
        <Skeleton height={100} />
        <Skeleton height={300} />
      </Screen>
    );
  }

  const f = finish.data;
  const moved = f.changes.filter((c) => c.decision !== 'skipped');
  return (
    <Screen
      title="Workout done"
      subtitle={f.session.name}
      footer={<Button label="Done" onPress={() => router.dismissTo('/')} />}>
      <Animated.View entering={FadeInDown.duration(300)}>
        <Card>
          <View style={ui.row}>
            <Stat label="Duration" value={formatDuration(f.totals.duration_sec)} />
            <Stat label="Sets" value={String(f.totals.sets)} />
            <Stat label="Volume" value={formatVolume(f.totals.volume_kg, unit)} />
          </View>
        </Card>
      </Animated.View>

      {f.prs.length ? (
        <>
          <SectionHeader title="Personal records" />
          {f.prs.map((pr, i) => (
            <Animated.View key={pr.exercise_id} entering={ZoomIn.springify().delay(150 + i * 80)}>
              <Card style={{ borderColor: color.accent }}>
                <View style={ui.between}>
                  <Text style={{ flex: 1 }}>{pr.exercise_name}</Text>
                  <Badge label="PR" tone="accent" />
                </View>
                <Text variant="caption" tone="muted">
                  Est. 1RM {formatLoad(pr.e1rm_kg, unit)} (was {formatLoad(pr.previous_best_kg, unit)})
                </Text>
              </Card>
            </Animated.View>
          ))}
        </>
      ) : null}

      {f.week_completed ? (
        <Card style={{ borderColor: color.success }}>
          <Text variant="label" style={{ color: color.success }}>
            WEEK COMPLETE → WEEK {f.program_week}
          </Text>
          {(f.week_notes ?? []).map((n) => (
            <Text key={n} tone="muted">
              {n}
            </Text>
          ))}
        </Card>
      ) : null}

      <SectionHeader title="Next session" />
      {moved.length === 0 ? (
        <Card>
          <Text tone="muted">Nothing logged against the plan — targets unchanged.</Text>
        </Card>
      ) : null}
      {moved.map((c, i) => {
        const badge = BADGES[c.decision] ?? { label: c.decision.toUpperCase(), tone: 'muted' as const };
        return (
          <Animated.View key={c.program_exercise_id} entering={FadeInDown.duration(250).delay(100 + i * 50)}>
            <Card style={{ gap: space.sm }}>
              <View style={ui.between}>
                <Text style={{ flex: 1, fontWeight: '700' }} numberOfLines={1}>
                  {c.exercise_name}
                </Text>
                <Badge label={badge.label} tone={badge.tone} />
              </View>
              <View style={ui.row}>
                <Text variant="label" tone="faint">
                  {target(c.before, unit)}
                </Text>
                <Text variant="label" tone="faint">
                  →
                </Text>
                <Text variant="label" tone="accent">
                  {target(c.after, unit)}
                </Text>
              </View>
              <Text variant="caption" tone="muted">
                {c.reason}
              </Text>
            </Card>
          </Animated.View>
        );
      })}
    </Screen>
  );
}
